"""Apply reviewed Romanian instability, peace and unit dispositions in one campaign action."""

from collections import defaultdict
from fractions import Fraction
from uuid import uuid4

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.axis_supply_data import AXIS_SOURCE_CITIES
from game.national_surrender import WESTERN_NAMES, seat_status, unit_nation
from game.naval_task_groups import NavalTaskGroups
from maps.mapping_fields import terrain_component_verified
from rules.combat_odds import printed_ground_strength
from rules.foundations import ceil_whole, to_fraction
from rules.movement import classify_campaign_movement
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


def homeland(view, site):
    return site is not None and nationality_key(view.starting_nationality(site) or "") in ROMANIAN_NAMES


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
        if not state or gid in engagements or state.get("cargo") or state.get("refueling"):
            raise ValueError("Resolve active naval combat, cargo or refueling before changing Romanian fleets.")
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


def political_ownership(view, force, removed, outcome):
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
    retained = set()
    for site, props in view.map_definitions.items():
        if view.hexes.get(site, {}).get("owner_side") != "axis" or not homeland(view, site):
            continue
        if any(definitions.get(unit["type_id"], {}).get("counter_category") == "Ground unit" for unit in occupants[site]):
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
    if outcome == "defected":
        friendly = defaultdict(list)
        for uid, unit in force.items():
            if uid not in removed and unit["hex_key"] is not None and definitions[unit["type_id"]].get("counter_category") in ("Ground unit", "Air unit"):
                friendly[unit["hex_key"]].append(unit)
        for site, romanians in friendly.items():
            axis_here = [unit for unit in occupants[site] if definitions.get(unit["type_id"], {}).get("counter_category") in ("Ground unit", "Air unit")]
            if axis_here:
                for unit in axis_here if homeland(view, site) else romanians:
                    category = definitions[unit["type_id"]]["counter_category"]
                    separation[unit["unit_id"]] = "air_escape" if category == "Air unit" else "retreat"
    else:
        own_transfers = {tuple(change["key"]) for change in result}
        for site in own_transfers | {tuple(item) for item in pending} | retained:
            for item in occupants[site]:
                if definitions.get(item["type_id"], {}).get("counter_category") == "Air unit":
                    separation[item["unit_id"]] = "air_escape"
    return result, pending, separation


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
    definitions = view.load_unit_definitions_lookup()
    force = {uid: unit for uid, unit in view.units.items() if (definition := definitions.get(unit["type_id"], {}))
             and unit_nation(definition) in ROMANIAN_NAMES and definition.get("counter_category") in COMBAT_COUNTERS}
    roll = view.dice_service.roll("1D10", manual_faces=decision_faces, purpose="Romanian defection") if decision == "demand" else None
    outcome = romanian_result(decision, roll)
    changes, dispositions, ownership, pending, separation, before, after, sides, port_dice = {}, {}, [], [], {}, {}, {}, {}, []
    if outcome != "stays_axis":
        groups = NavalTaskGroups(view).states()
        faces = iter(unit_faces) if unit_faces is not None else None

        def digit(label):
            return view.dice_service.roll("1D10", manual_faces=None if faces is None else [next(faces, None)], purpose=label)

        shipping = defaultdict(list)
        for uid, unit in sorted(force.items()):
            definition = definitions[unit["type_id"]]
            if definition.get("review_status") != "Verified" or unit.get("naval_cargo"):
                raise ValueError("Review Romanian counters and unload embarked forces before resolving peace.")
            if outcome == "surrendered":
                dispositions[uid] = {"result": "removed"}
                continue
            category = definition["counter_category"]
            if category != "Naval unit":
                die = digit(f"Romanian unit disposition · {unit['name']}")
                modifier = land_air_modifier(view, unit, definition)
                dispositions[uid] = {"result": "removed" if romanian_roll(die) + modifier >= 6 else "defects",
                                     "roll": die, "modifier": modifier, "mode": "field"}
                continue
            site = unit["hex_key"]
            state = groups.get(unit.get("naval_task_group"))
            port = state["port"] if state else (view.map_definitions.get(site, {}).get("port") or {}).get("type") in PORT_BASING_CAPACITY
            if not port:
                dispositions[uid] = {"result": "defects", "mode": "sea"}
                continue
            ratings = (definition.get("naval") or {}).get(view.effective_unit_face(unit), {})
            code = ratings.get("ship_type")
            if code in ("NSP", "LC"):
                shipping[(site, code)].append(uid)
                continue
            die = digit(f"Romanian port escape · {unit['name']}")
            value = romanian_roll(die)
            result = "escape" if value <= 5 else "captured" if value == 6 else "scuttled"
            dispositions[uid] = {"result": result, "roll": die, "mode": "port"}
            if result == "captured" and ratings.get("protection") not in (None, "", "Unknown", "N/A"):
                value = to_fraction(ratings["protection"])
                if value.denominator == 1 and 0 < value <= len(HIT_POINTS):
                    dispositions[uid]["capture_hits"] = str(ceil_whole(Fraction(HIT_POINTS[int(value) - 1], 2)))
        for (site, code), units in sorted(shipping.items()):
            die = digit(f"Romanian port capture · {code}")
            count = len(units) * romanian_roll(die) // 10
            captured = set(units[:count])
            port_dice.append({"site": list(site), "code": code, "units": units, "roll": die})
            for uid in units:
                dispositions[uid] = {"result": "captured", "mode": "shipping", "available_turn": row["window"][0] + 6} if uid in captured else {
                    "result": "escape", "mode": "shipping"}
        if faces is not None and next(faces, None) is not None:
            raise ValueError("Supply one digit per Romanian unit or port capture roll.")
        removed = {uid for uid, order in dispositions.items() if order["result"] in ("removed", "captured", "scuttled")}
        changes = {uid: {"unit_id": uid, "before": force[uid], "after": None} for uid in sorted(removed)}
        before, after, sides = task_group_changes(view, force, dispositions, changes, outcome)
        ownership, pending, separation = political_ownership(view, force, removed, outcome)
        separation.update({uid: "naval_escape" for uid, order in dispositions.items() if order["result"] == "escape"})
    row.update(result=outcome, roll=roll, dispositions=dispositions, port_rolls=port_dice,
               counter_changes=list(changes.values()), ownership_changes=ownership, pending_sites=pending,
               pending_separation=separation, before_groups=before, after_groups=after, group_sides=sides)
    pictures = {uid: face_pixmap(item["after"], view.counter_project_dir)
                for uid, item in changes.items() if item["after"] and item["after"]["hex_key"] is not None}
    append_event(view.action_history, ROMANIAN_DEFECTION, row, f"Romanian peace · {outcome.replace('_', ' ')}")
    view.apply_hex_ownership(ownership, "after")
    view.apply_combat_counter_snapshots(list(changes.values()), "after", pictures)
    view.stack_changed.emit()
    view.history_changed.emit()
    return row
