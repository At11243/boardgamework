"""Apply reviewed Romanian instability, peace and unit dispositions in one campaign action."""

from collections import defaultdict
from fractions import Fraction
from uuid import uuid4

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.axis_supply_data import AXIS_SOURCE_CITIES
from game.combat_retreat import CombatRetreatPlan
from game.national_surrender import WESTERN_NAMES, reviewed_country_terms, seat_status, unit_nation
from game.naval_task_groups import NavalTaskGroups
from maps.mapping_fields import terrain_component_verified
from rules.combat_odds import printed_ground_strength
from rules.defection_transport import defection_transport_allocation
from rules.foundations import ceil_whole, to_fraction
from rules.movement import classify_campaign_movement
from rules.national_defection import FINNISH_DECISION, FINNISH_NAMES, FINNISH_RETREAT, finnish_rejection_result, validate_finnish_decision_history
from rules.naval_combat import HIT_POINTS
from rules.naval_task_groups import surface_group_type
from rules.opening_setup import PORT_BASING_CAPACITY
from rules.rail import RAIL_TYPES
from rules.romanian_defection import (ROMANIAN_DEFECTION, ROMANIAN_NAMES, romanian_campaign_state, romanian_conditions,
                                      romanian_result, romanian_roll)
from rules.sides import nationality_key


ROMANIAN_CAPITAL = tuple(site for site, (name, _) in AXIS_SOURCE_CITIES["romania"].items() if name == "Bucharest")
COMBAT_COUNTERS = {"Ground unit", "Air unit", "Naval unit"}
WESTERN_PEACE_FORCES = WESTERN_NAMES | {"poland", "polish", "france", "french", "norway", "norwegian", "greece", "greek",
                                       "belgium", "belgian", "netherlands", "dutch"}
ROMANIAN_CITY_TYPES = {"Great City", "Major City", "Small City"}
TRANSPORT_LINES = set(RAIL_TYPES) | {"Tarmac Road", "Metalled Road", "Gravel Road", "Track", "Poor Road"}


def entries(view):
    history = view.action_history
    return history["entries"][:history["cursor"]]


def record_romanian_instability(view, *, romanian_cf, axis_isolated_sp, ruling):
    if not view.board_records or view.history_blocked() or not ruling.strip():
        raise ValueError("Record the reviewed replacement and isolated-loss evidence in an open campaign.")
    row = {"operation": "instability", "window": view.movement_window(),
           "date": [view.turn_state[key] for key in ("year", "month", "half")],
           "romanian_cf": str(to_fraction(romanian_cf)), "axis_isolated_sp": str(to_fraction(axis_isolated_sp)),
           "ruling": ruling.strip(), "counter_changes": [], "ownership_changes": []}
    romanian_conditions(row)
    append_event(view.action_history, ROMANIAN_DEFECTION, row, "Romania becomes unstable")
    view.history_changed.emit()
    return row


def homeland(view, site, names=ROMANIAN_NAMES):
    return site is not None and nationality_key(view.starting_nationality(site) or "") in names


def peace_evidence(view, basis, sites, soviet_supply):
    definitions = view.load_unit_definitions_lookup()
    selected = {view.canonical_hex_key(site) for site in sites}
    if basis == "western":
        strengths = defaultdict(Fraction)
        for unit in view.units.values():
            site = unit["hex_key"]
            definition = definitions.get(unit["type_id"], {})
            if not site or selected and site not in selected or definition.get("counter_category") != "Ground unit":
                continue
            if (view.campaign_unit_side(definition) != "allied" or unit_nation(definition) not in WESTERN_PEACE_FORCES
                    or not homeland(view, site)):
                continue
            value = printed_ground_strength(definition, view.effective_unit_face(unit), attacking=True)
            if value is None or definition.get("review_status") != "Verified":
                raise ValueError("Review all qualifying Western Allied ground factors before checking the threshold.")
            strengths[site] += value
        strongest = max(sorted(strengths), key=strengths.get, default=None)
        return {"western_cf": str(strengths[strongest]) if strongest else "0", "sites": [list(strongest)] if strongest else []}
    if basis not in ("bucharest", "soviet_cities") or not soviet_supply:
        raise ValueError("Confirm Soviet possession and full General Supply from eligible Soviet sources.")
    capital = {view.canonical_hex_key(site) for site in ROMANIAN_CAPITAL}
    if basis == "bucharest":
        selected = capital
    else:
        if selected & capital:
            raise ValueError("Use the Bucharest provision when reviewing the capital.")
    cities = set()
    for site in selected:
        props = view.map_definitions.get(site, {})
        settlement = props.get("settlement") or {}
        name = settlement.get("name")
        if (not terrain_component_verified(props) or not homeland(view, site) or view.hexes.get(site, {}).get("owner_side") != "allied"
                or not (settlement.get("type") in ROMANIAN_CITY_TYPES or site in capital)):
            raise ValueError("Choose reviewed Romanian cities held by the Soviets.")
        if site in capital:
            cities.add("Bucharest")
        elif name:
            cities.add(name.strip().casefold())
        else:
            raise ValueError("Each qualifying city must have a reviewed printed name.")
    return {"cities": sorted(cities), "sites": [list(site) for site in sorted(selected)], "soviet_supply": True}


def land_air_modifier(view, unit, definition):
    face = view.effective_unit_face(unit)
    face_data = definition.get("faces", {}).get(face, {})
    kind = (face_data.get("unit_type_override") or definition.get("unit_type") or "").casefold()
    if definition.get("counter_category") == "Air unit":
        return 0
    movement = classify_campaign_movement(definition, unit, active_face=face).get("value") or {}
    return 2 if movement.get("is_motorised") or movement.get("is_cavalry") or "cavalry" in kind or "parachute" in kind or kind == "airborne" else 0


def task_group_changes(view, force, dispositions, changes, outcome):
    groups = NavalTaskGroups(view)
    before, after, sides = {}, {}, {}
    current = groups.states()
    engagements = groups.engagements()
    definitions = view.load_unit_definitions_lookup()
    affected = {unit["naval_task_group"] for unit in force.values() if unit.get("naval_task_group")}
    for gid in sorted(affected):
        state = current.get(gid)
        if (not state or gid in engagements or state.get("cargo") or state.get("refueling")
                or any(view.units.get(uid, {}).get("landing_barge_cargo") for uid in state["members"])):
            raise ValueError("Resolve active naval combat, cargo or refueling before changing national fleets.")
        before[gid] = state
        local = [uid for uid in state["members"] if uid not in force]
        defectors = [uid for uid in state["members"] if uid in force and dispositions[uid]["result"] in ("defects", "escape")]
        if local:
            after[gid] = {**state, "members": local}
            sides[gid] = "axis"
        if outcome == "defected" and defectors:
            new_id = uuid4().hex if local else gid
            ratings = [definitions[force[uid]["type_id"]]["naval"][view.effective_unit_face(force[uid])] for uid in defectors]
            kind, allowance = surface_group_type([(rating["ship_type"], to_fraction(rating["tactical_speed"])) for rating in ratings])
            after[new_id] = {**state, "members": defectors, "kind": kind, "allowance": allowance}
            sides[new_id] = "allied"
            for uid in defectors:
                if new_id != gid:
                    changes[uid] = {"unit_id": uid, "before": force[uid],
                                    "after": {**force[uid], "naval_task_group": new_id}}
    return before, after, sides


def political_ownership(view, force, removed, outcome, names):
    definitions = view.load_unit_definitions_lookup()
    occupants, other_occupants = defaultdict(list), defaultdict(list)
    other_units = {uid: unit for uid, unit in view.units.items() if uid not in force}
    for unit in other_units.values():
        if unit["hex_key"] is None:
            continue
        other_occupants[unit["hex_key"]].append(unit)
        if view.campaign_unit_side(definitions.get(unit["type_id"], {})) == "axis":
            occupants[unit["hex_key"]].append(unit)
    network = {site for link in view.transport_segments.values() if link["type"] in TRANSPORT_LINES
               for site in (link["source_key"], link["target_key"])}
    projections = definitions
    if outcome == "defected":
        projections = dict(definitions)
        for uid, unit in force.items():
            if uid not in removed and unit["hex_key"] is not None:
                projections[unit["type_id"]] = {**definitions[unit["type_id"]], "nationality": "Soviet Union"}
                other_units[uid] = unit
                other_occupants[unit["hex_key"]].append(unit)
    result, pending, separation = [], [], {}
    retained, unvisited = set(), {}
    occupying = COMBAT_COUNTERS if names == FINNISH_NAMES else {"Ground unit"}
    for site, props in view.map_definitions.items():
        if not homeland(view, site, names):
            continue
        record = view.hexes.get(site)
        if record is None and names == FINNISH_NAMES:
            record = view.movement_hex_record(site)
        owner = (record or {}).get("owner_side")
        if owner != "axis":
            if owner is None and names == FINNISH_NAMES:
                pending.append(list(site))
            continue
        if any(definitions.get(unit["type_id"], {}).get("counter_category") in occupying for unit in occupants[site]):
            retained.add(site)
            continue
        if outcome == "surrendered" and site in network:
            retained.add(site)
            continue
        if outcome == "surrendered" and props.get("transport_review_status") != "Verified":
            pending.append(list(site))
            continue
        zoi, contested = view.hex_zoi_contest(site, "allied", units=other_units, supply_evidence=(projections, other_occupants))
        if zoi == "Unknown":
            pending.append(list(site))
        elif zoi != "None" and not contested:
            retained.add(site)
        else:
            result.append({"key": list(site), "before": "axis", "after": "allied"})
            if site not in view.hexes:
                unvisited[site] = record
    if outcome == "defected":
        friendly = defaultdict(list)
        for uid, unit in force.items():
            if uid not in removed and unit["hex_key"] is not None and definitions[unit["type_id"]].get("counter_category") in ("Ground unit", "Air unit"):
                friendly[unit["hex_key"]].append(unit)
        for site, defecting in friendly.items():
            axis_here = [unit for unit in occupants[site] if definitions.get(unit["type_id"], {}).get("counter_category") in ("Ground unit", "Air unit")]
            if axis_here:
                for unit in axis_here if homeland(view, site, names) else defecting:
                    category = definitions[unit["type_id"]]["counter_category"]
                    separation[unit["unit_id"]] = "air_escape" if category == "Air unit" else "retreat"
    else:
        own_transfers = {tuple(change["key"]) for change in result}
        for site in own_transfers | {tuple(item) for item in pending} | retained:
            for item in occupants[site]:
                if definitions.get(item["type_id"], {}).get("counter_category") == "Air unit":
                    separation[item["unit_id"]] = "air_escape"
    return result, pending, separation, unvisited


def record_romanian_peace(view, *, basis, decision, ruling, sites=(), soviet_supply=False,
                         decision_faces=None, unit_faces=None):
    if not view.board_records or view.history_blocked() or not ruling.strip():
        raise ValueError("Open the campaign and confirm reviewed Romanian peace evidence.")
    instability, previous = romanian_campaign_state(entries(view))
    if not instability or previous or "romania" in seat_status(view)[1]:
        raise ValueError("Romania must be unstable and awaiting its one peace decision.")
    row = {"operation": "peace", "window": view.movement_window(), "turn_start": view.turn_state["at_game_turn_start"],
           "date": [view.turn_state[key] for key in ("year", "month", "half")], "basis": basis,
           "decision": decision, "ruling": ruling.strip(), **peace_evidence(view, basis, sites, soviet_supply)}
    romanian_conditions(row)
    if decision not in ("accept", "demand"):
        raise ValueError("Choose acceptance or demand defection.")
    roll = view.dice_service.roll("1D10", manual_faces=decision_faces, purpose="Romanian defection") if decision == "demand" else None
    return apply_peace(view, row, ROMANIAN_DEFECTION, ROMANIAN_NAMES, "Romanian", romanian_result(decision, roll), roll, unit_faces)


def record_finnish_rejection(view, *, decision, sites, supplied, complete, confirmed, ruling, unit_faces=None):
    if not view.board_records or view.history_blocked() or not confirmed or not ruling.strip():
        raise ValueError("Confirm the Finnish armistice evidence and the player's decision.")
    if view.campaign_identity().side("finland") != "axis" or "finland" in seat_status(view)[1]:
        raise ValueError("Finland must be an Axis belligerent awaiting its armistice decision.")
    if validate_finnish_decision_history(entries(view)):
        raise ValueError("Finland's armistice decision has already been settled.")
    date, evidence = reviewed_country_terms(view, "finland", "finnish_armistice", sites, supplied, complete,
                                            "0", False, check_acceptance=False)
    row = {"operation": "peace", "window": view.movement_window(), "turn_start": view.turn_state["at_game_turn_start"],
           "date": date, "decision": decision, "ruling": ruling.strip(), "sites": evidence["sites"],
           "supplied": supplied, "complete": complete}
    return apply_peace(view, row, FINNISH_DECISION, FINNISH_NAMES, "Finnish", finnish_rejection_result(row), None, unit_faces)


def apply_peace(view, row, kind, names, label, outcome, roll, unit_faces):
    definitions = view.load_unit_definitions_lookup()
    force = {uid: unit for uid, unit in view.units.items() if (definition := definitions.get(unit["type_id"], {}))
             and unit_nation(definition) in names and definition.get("counter_category") in COMBAT_COUNTERS
             and (kind == ROMANIAN_DEFECTION or unit["hex_key"] is not None or unit.get("naval_cargo")
                  or unit.get("off_map_location"))}
    changes, dispositions, ownership, pending, separation, before, after, sides, port_dice = {}, {}, [], [], {}, {}, {}, {}, []
    unvisited = {}
    if outcome != "stays_axis":
        groups = NavalTaskGroups(view).states()
        faces = iter(unit_faces) if unit_faces is not None else None

        def digit(label):
            return view.dice_service.roll("1D10", manual_faces=None if faces is None else [next(faces, None)], purpose=label)

        shipping = defaultdict(dict)
        for uid, unit in sorted(force.items()):
            definition = definitions[unit["type_id"]]
            if definition.get("review_status") != "Verified" or unit.get("naval_cargo"):
                raise ValueError(f"Review {label} counters and unload embarked forces before resolving peace.")
            if kind == FINNISH_DECISION and definition["counter_category"] == "Naval unit" and unit["hex_key"] is None:
                raise ValueError("Bring off-map Finnish ships to reviewed bases or sea anchors before resolving defection.")
            if outcome == "surrendered":
                dispositions[uid] = {"result": "removed"}
                continue
            category = definition["counter_category"]
            if category != "Naval unit":
                die = digit(f"{label} unit disposition · {unit['name']}")
                modifier = land_air_modifier(view, unit, definition)
                dispositions[uid] = {"result": "removed" if romanian_roll(die) + modifier >= 6 else "defects",
                                     "roll": die, "modifier": modifier, "mode": "field"}
                continue
            site = unit["hex_key"]
            state = groups.get(unit.get("naval_task_group"))
            props = view.map_definitions.get(site, {})
            port = state["port"] if state else (props.get("port") or {}).get("type") in PORT_BASING_CAPACITY
            if kind == FINNISH_DECISION and not state and (
                    port and not props.get("port_component_verification_source")
                    or not port and (props.get("surface") != "Water" or not terrain_component_verified(props))):
                raise ValueError("Review whether each Finnish ship is at a port or at sea.")
            if not port:
                dispositions[uid] = {"result": "defects", "mode": "sea"}
                continue
            ratings = (definition.get("naval") or {}).get(view.effective_unit_face(unit), {})
            code = ratings.get("ship_type")
            if code in ("NSP", "LC"):
                if unit.get("landing_barge_cargo") or unit.get("tanker_fuel"):
                    raise ValueError("Review loaded landing barges or tankers before resolving the port disposition.")
                capacity = (to_fraction((ratings.get("capacity_code") or "").removesuffix("D"))
                            - unit.get("nsp_losses", 0)) if code == "NSP" else Fraction(1)
                if capacity < 1 or capacity.denominator != 1:
                    raise ValueError("Review the remaining whole transport points before resolving defection.")
                shipping[(site, code)][uid] = int(capacity)
                continue
            die = digit(f"{label} port escape · {unit['name']}")
            value = romanian_roll(die)
            result = "escape" if value <= 5 else "captured" if value == 6 else "scuttled"
            dispositions[uid] = {"result": result, "roll": die, "mode": "port"}
            if result == "captured" and ratings.get("protection") not in (None, "", "Unknown", "N/A"):
                value = to_fraction(ratings["protection"])
                if value.denominator == 1 and 0 < value <= len(HIT_POINTS):
                    dispositions[uid]["capture_hits"] = str(ceil_whole(Fraction(HIT_POINTS[int(value) - 1], 2)))
        for (site, code), capacities in sorted(shipping.items()):
            port_roll = {"site": list(site), "code": code, "units": list(capacities), "capacities": capacities,
                         "roll": digit(f"{label} port capture · {code}")}
            allocation = defection_transport_allocation(port_roll)
            port_roll["prize_ids"] = {uid: uuid4().hex for uid, count in allocation.items() if count}
            port_dice.append(port_roll)
            for uid, count in allocation.items():
                dispositions[uid] = {"result": "captured" if count == capacities[uid] else "escape", "mode": "shipping",
                                     "captured_points": count}
                if count:
                    dispositions[uid]["available_turn"] = row["window"][0] + 6
        if faces is not None and next(faces, None) is not None:
            raise ValueError(f"Supply one digit per {label} unit or port capture roll.")
        removed = {uid for uid, order in dispositions.items() if order["result"] in ("removed", "captured", "scuttled")}
        changes = {uid: {"unit_id": uid, "before": force[uid], "after": None} for uid in sorted(removed)}
        before, after, sides = task_group_changes(view, force, dispositions, changes, outcome)
        ownership, pending, separation, unvisited = political_ownership(view, force, removed, outcome, names)
        for port_roll in port_dice:
            site = tuple(port_roll["site"])
            if (view.hexes.get(site, {}).get("owner_side") == "axis"
                    and view.map_definitions.get(site, {}).get("port_component_verification_source")
                    and not any(tuple(change["key"]) == site for change in ownership)):
                port_roll["recipient"] = "axis"
            for uid in port_roll["prize_ids"]:
                if uid not in removed:
                    original = force[uid]
                    change = changes.setdefault(uid, {"unit_id": uid, "before": original, "after": dict(original)})
                    change["after"]["nsp_losses"] = original.get("nsp_losses", 0) + dispositions[uid]["captured_points"]
        separation.update({uid: "naval_escape" for uid, order in dispositions.items() if order["result"] == "escape"})
    row.update(result=outcome, roll=roll, dispositions=dispositions, port_rolls=port_dice,
               counter_changes=list(changes.values()), ownership_changes=ownership, pending_sites=pending,
               pending_separation=separation, before_groups=before, after_groups=after, group_sides=sides)
    if kind == FINNISH_DECISION:
        row["separation_origins"] = {uid: list(view.units[uid]["hex_key"]) for uid in separation}
    pictures = {uid: face_pixmap(item["after"], view.counter_project_dir)
                for uid, item in changes.items() if item["after"] and item["after"]["hex_key"] is not None}
    append_event(view.action_history, kind, row, f"{label} peace · {outcome.replace('_', ' ')}")
    view.hexes.update(unvisited)
    view.apply_hex_ownership(ownership, "after")
    view.apply_combat_counter_snapshots(list(changes.values()), "after", pictures)
    view.stack_changed.emit()
    view.history_changed.emit()
    return row


def record_finnish_retreat(view, uid, path, *, ruling, stacking_reduction=False):
    history = entries(view)
    source = next((entry for entry in history if entry["kind"] == FINNISH_DECISION), None)
    unit = view.units.get(uid)
    if (not source or source["payload"]["pending_separation"].get(uid) != "retreat" or not unit
            or view.history_blocked() or not ruling.strip()):
        raise ValueError("Choose a pending ground retreat and record the reviewed separation evidence.")
    order = source["payload"]
    origin = unit["hex_key"]
    if (tuple(order["separation_origins"][uid]) != origin or order["window"][0] != view.movement_window()[0]
            or any(entry["kind"] == FINNISH_RETREAT and entry["payload"]["counter_changes"][0]["unit_id"] == uid
                   for entry in history)):
        raise ValueError("Complete the pending retreat from its original hex in the defection Game Turn.")
    definitions = view.load_unit_definitions_lookup()
    side = view.campaign_unit_side(definitions.get(unit["type_id"]))
    ignored = [other for other, resident in view.units.items()
               if (view.campaign_unit_side(definitions.get(resident["type_id"])) == "axis" if side == "allied"
                   else unit_nation(definitions.get(resident["type_id"], {})) in FINNISH_NAMES)]
    plan = CombatRetreatPlan(view, None, origin, side, definitions, [uid], ignore_zoi=ignored)
    path = [view.canonical_hex_key(site) for site in path]
    for destination in path or [None]:
        choices = [choice for choice in plan.choices(uid, allow_ezoi=True) if choice.destination == destination]
        if not choices:
            raise ValueError("Choose a legal retreat with the priority required by Rule 10.G.2.")
        choice = next((option for option in choices if option.effect == "stacking reduction"), choices[0]) if stacking_reduction else choices[0]
        plan.choose(uid, choice, allow_ezoi=True)
    if plan.pending:
        raise ValueError("Continue the retreat through the overstacked hexes until stacking is legal.")
    after = plan.units.get(uid)
    change = {"unit_id": uid, "before": unit, "after": after}
    ownership = []
    if (side == "axis" and homeland(view, origin, FINNISH_NAMES)
            and view.hexes[origin].get("owner_side") == "axis"
            and not any(resident["hex_key"] == origin and view.campaign_unit_side(definitions.get(resident["type_id"])) == "axis"
                        and definitions.get(resident["type_id"], {}).get("counter_category") in COMBAT_COUNTERS
                        for resident in plan.units.values())):
        level, contested = view.hex_zoi_contest(origin, "allied", units=plan.units)
        if level == "None" or level != "Unknown" and contested:
            ownership.append({"key": list(origin), "before": "axis", "after": "allied"})
    row = {"source_id": source["action_id"], "window": view.movement_window(), "ruling": ruling.strip(),
           "path": [list(site) for site in plan.paths[uid]], "effects": plan.effects[uid],
           "counter_changes": [change], "ownership_changes": ownership}
    pictures = {uid: face_pixmap(after, view.counter_project_dir)} if after else {}
    new_hexes = {site: view.movement_hex_record(site) for site in plan.paths[uid] if site not in view.hexes}
    append_event(view.action_history, FINNISH_RETREAT, row, f"Finnish defection retreat · {unit['name']}")
    view.hexes.update(new_hexes)
    view.apply_combat_counter_snapshots([change], "after", pictures)
    view.apply_hex_ownership(ownership, "after")
    view.stack_changed.emit()
    view.history_changed.emit()
    return row
