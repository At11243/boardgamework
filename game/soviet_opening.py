"""Ground shock for the guided June II 1941 invasion, R16a 17.C.10.h.i."""

from collections import defaultdict, deque
from fractions import Fraction

from game.action_history import append_event
from game.ground_special_effects import active_kind
from game.soviet_campaign import soviet_campaign_state
from game.soviet_politics import soviet_ground
from rules.foundations import decision_result, source_locator, to_fraction
from rules.soviet_politics import SOVIET_POCKET_SURRENDER
from rules.turn_sequence import evaluate_hex_stacking, unit_stacking_points


SHOCK_SOURCE = source_locator("R16a", "17.C.10.h.i", printed_page=159, pdf_page=161)
INCOMPETENCE_SOURCE = source_locator("R16a", "17.C.10.h.i.8", printed_page=160, pdf_page=162)
INVASION_DATES = {(1941, 6, "II"): 1, (1941, 7, "I"): 2, (1941, 7, "II"): 3}


def guided_invasion_turn(view):
    if getattr(view, "campaign_metadata", {}).get("opening_setup", {}).get("stage") != "complete":
        return None
    turn = view.turn_state
    return INVASION_DATES.get((turn["year"], turn["month"], turn["half"]))


def shock_zoi(invasion_turn, zoi, zone):
    if not invasion_turn or not zone or zone == "A":
        return zoi
    if zoi == "Full":
        return "Reduced"
    return "None" if invasion_turn == 1 and zoi == "Reduced" else zoi


def shock_pursuit(invasion_turn, classification):
    if not invasion_turn:
        return None
    info = classification["value"]
    kind = classification["inputs"].get("unit_type") or ""
    motor = info.get("is_motorised") or info.get("is_semi_motorised")
    if invasion_turn != 1 and not (motor or "Infantry" in kind):
        return None
    source = SHOCK_SOURCE if invasion_turn == 1 else INCOMPETENCE_SOURCE
    return decision_result("prohibited", "Soviet ground Pursuit is restricted during the invasion (R16a 17.C.10.h.i).",
                           value={"movement_points": 0, "one_hex_only": False, "can_overrun": False}, sources=[source])


def shock_artillery_cover(view, roles, definitions):
    """Return whether verified non-coastal guns reach two artillery SP."""
    arty_sp, unresolved = Fraction(0), False
    for uid, kind in roles.items():
        if kind == "coastal":
            continue
        unit = view.units[uid]
        definition = definitions[unit["type_id"]]
        finding = unit_stacking_points(definition, active_face=view.effective_unit_face(unit))
        if finding["status"] != "allowed":
            unresolved = True
        else:
            arty_sp += to_fraction(finding["value"]["sp"])
    if arty_sp >= 2:
        return True
    return None if unresolved else False


def shock_stacking_limits(invasion_turn, settlement, has_army_hq):
    if invasion_turn == 1:
        return (20, 4) if has_army_hq else (16, 3) if settlement == "Major City" else (12, 3)
    return (22, 5) if has_army_hq else (16, 4) if settlement == "Major City" else (16, 3)


def campaign_stacking(view, props, entries):
    invasion_turn = guided_invasion_turn(view)
    if not invasion_turn or not any(soviet_ground(view, row["definition"]) for row in entries):
        return evaluate_hex_stacking(props, entries)
    props = props or {}
    reviewed_city = "Verified" in (props.get("review_status"), props.get("details_review_status"))
    settlement = ((props.get("settlement") or {}).get("type")) if reviewed_city else None
    army_hq = any(
        not row.get("problem") and soviet_ground(view, row["definition"])
        and active_kind(row["definition"], row.get("active_face", "front")) == "Army HQ"
        for row in entries
    )
    cap = shock_stacking_limits(invasion_turn, settlement, army_hq)
    source = SHOCK_SOURCE if invasion_turn == 1 else INCOMPETENCE_SOURCE
    stacking = evaluate_hex_stacking(props, entries, national_limit=cap, national_source=source)
    if not reviewed_city and not army_hq and stacking["status"] == "prohibited":
        possible_city = shock_stacking_limits(invasion_turn, "Major City", False)
        if evaluate_hex_stacking(props, entries, national_limit=possible_city, national_source=source)["status"] != "prohibited":
            return decision_result("insufficient_information", "Verify whether the hex is a Major City for Soviet opening stacking.",
                                   sources=[source])
    return stacking


def opening_pocket(view, origin):
    """Review a connected stack group and test each outer edge for Axis encirclement."""
    if guided_invasion_turn(view) != 1 or view.turn_state["at_game_turn_start"]:
        raise ValueError("Opening pocket surrender applies during the guided June II 1941 invasion.")
    return isolated_pocket(view, origin)


def isolated_pocket(view, origin):
    definitions = view.load_unit_definitions_lookup()
    occupants = defaultdict(list)
    friendly, axis, uncertain = set(), set(), set()
    for unit in view.units.values():
        site = unit["hex_key"]
        if site is None or unit.get("mission") or unit.get("naval_cargo"):
            continue
        occupants[site].append(unit)
        definition = definitions.get(unit["type_id"], {})
        category = definition.get("counter_category")
        if category not in (None, "", "Unknown", "Ground unit"):
            continue
        side = view.campaign_unit_side(definition)
        if category != "Ground unit" or definition.get("review_status") != "Verified" or side is None:
            uncertain.add(site)
        elif side == "allied":
            friendly.add(site)
        elif side == "axis":
            axis.add(site)
    if origin not in friendly:
        raise ValueError("Select a hex in the Soviet pocket.")
    group, boundary, queue = {origin}, set(), deque([origin])
    while queue:
        here = queue.popleft()
        neighbors = {key for key, _ in view.movement_neighbors(here, {})}
        if len(neighbors) != 6:
            raise ValueError("The selected group touches an unresolved map edge. Review that pocket manually.")
        for site in neighbors - group:
            if site in friendly:
                group.add(site)
                queue.append(site)
            else:
                boundary.add(site)
    boundary.difference_update(group)
    if uncertain & (group | boundary):
        raise ValueError("Verify nearby ground counters and their allegiance before applying pocket surrender.")
    evidence, gaps = (definitions, occupants), {}
    for site in sorted(boundary - axis):
        level = view.get_hex_ezoi_level(site, "allied", supply_evidence=evidence, evidence_gaps=gaps)
        if level not in ("Full", "Reduced"):
            ref = view.mapped_hex_reference(site)
            if level == "Unknown":
                raise ValueError(f"Review unresolved influence at {ref} before applying pocket surrender.")
            raise ValueError(f"The group can reach {ref} outside Axis occupation or influence.")
    units = {
        unit["unit_id"]: unit for site in group for unit in occupants[site]
        if soviet_ground(view, definitions.get(unit["type_id"], {})) and view.ground_supply_status(unit) in ("U1", "U2", "U3")
    }
    if not units:
        raise ValueError("Record isolation for the Soviet ground counters in Supply Review before applying surrender.")
    return group, boundary, units


def surrender_opening_pocket(view, origin, *, confirmed, ruling, governmental_chaos=False):
    if not view.board_records or view.history_blocked() or confirmed is not True or not ruling.strip():
        raise ValueError("Confirm the pocket and current isolation, and record the surrender evidence.")
    if governmental_chaos:
        capital = soviet_campaign_state(view).capital
        if not capital or capital["window"][0] != view.turn_state["game_turn"]:
            raise ValueError("Record isolated pocket surrender during the capital displacement Game Turn.")
        group, boundary, units = isolated_pocket(view, origin)
    else:
        group, boundary, units = opening_pocket(view, origin)
    changes = [{"unit_id": uid, "before": units[uid], "after": None} for uid in sorted(units)]
    row = {"window": view.movement_window(), "origin": list(origin), "group": [list(key) for key in sorted(group)],
           "boundary": [list(key) for key in sorted(boundary)], "ruling": ruling.strip(), "counter_changes": changes}
    if governmental_chaos:
        row["trigger"] = "governmental_chaos"
    append_event(view.action_history, SOVIET_POCKET_SURRENDER, row,
                 f"{len(changes)} isolated Soviet ground counters surrender at {view.mapped_hex_reference(origin)}")
    view.apply_combat_counter_snapshots(changes, "after", {})
    view.stack_changed.emit()
    view.history_changed.emit()
    return row
