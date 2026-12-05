"""Post a reviewed OB conversion as one counter and replacement-pool action."""

from copy import deepcopy

from counters.counter_faces import face_pixmap, flipped_instance, validate_assignment
from game.action_history import append_event
from game.air_replacements import AirReplacements
from game.air_transfer import AirMission
from maps.mapping_fields import details_component_verified
from rules.air_replacements import air_steps
from rules.sides import nationality_key
from rules.soviet_guards import (
    GUARDS_AIR, GUARDS_AIR_COSTS, GUARDS_CONVERSION, GUARDS_FORMATION,
    GUARDS_FIXED_RIFLE, GUARDS_PHASES, GUARDS_RIFLE, MOSKVA_GUARDS, SOVIET_FORMATIONS,
    formation_source_matches, formation_target,
)
from rules.soviet_special_units import verified_soviet_ground
from rules.turn_sequence import phasing_side


def convert_guards(view, target, *, historical, confirmed, ruling, theatre="Barbarossa", uid=None):
    if uid is None:
        uid = view.selected_unit_id
    unit = view.units.get(uid)
    if (not view.board_records or view.history_blocked() or not confirmed or not ruling.strip()
            or phasing_side(view.turn_state) != "allied" or view.turn_state["at_game_turn_start"]
            or unit is None or unit["hex_key"] is None or unit.get("mission") or unit.get("naval_cargo")):
        raise ValueError("Select the eligible counter and confirm the OB conversion during Soviet Initial Phase.")
    definitions = view.load_unit_definitions_lookup()
    definition = definitions.get(unit["type_id"], {})
    face = view.effective_unit_face(unit)
    armour = 0
    if target == "1M":
        kind = "ground"
        status = definition.get("faces", {}).get(face, {}).get("status")
        if unit["type_id"] != MOSKVA_GUARDS[0] or not verified_soviet_ground(definition) or status not in ("Reduced", "Full strength"):
            raise ValueError("Choose the verified 1 Moskva Mechanised Division.")
        target_id, target_face, name, debits = MOSKVA_GUARDS[1], "front", "1M Guards Motor Rifle Division", []
        armour = 2 if status == "Full strength" else 1
    elif target in GUARDS_FIXED_RIFLE:
        kind = "ground"
        source, target_id, target_face, source_name, required_site = GUARDS_FIXED_RIFLE[target]
        status = definition.get("faces", {}).get(face, {}).get("status")
        if unit["type_id"] != source or not verified_soviet_ground(definition) or status != "Reduced":
            raise ValueError(f"Select the verified reduced {source_name} for this conversion.")
        if required_site and view.mapped_hex_reference(unit["hex_key"]) != required_site:
            raise ValueError(f"This conversion takes place at Krasnodar ({required_site}).")
        name = "2M Guards Semi-Motorised Rifle Division" if target == "2M" else f"{target} Guards Rifle Division"
        debits = []
    elif target in GUARDS_RIFLE:
        kind = "ground"
        target_id, printed_source = GUARDS_RIFLE[target]
        designation = definition.get("designation") or ""
        if (not verified_soviet_ground(definition) or definition.get("unit_type") != "Infantry"
                or definition.get("unit_size") != "Division"
                or definition.get("faces", {}).get(face, {}).get("status") != "Reduced"
                or "guard" in (definition.get("service") or "").casefold()):
            raise ValueError("Choose a verified reduced Soviet rifle division.")
        if historical and designation != f"Infantry Division {printed_source}":
            raise ValueError(f"The paired historical source is Rifle Division {printed_source}.")
        target_face, name, debits = "back", f"{target} Guards Rifle Division", []
    elif target in GUARDS_AIR:
        kind = "air"
        source_id, target_id, arp_type = GUARDS_AIR[target]
        if (unit["type_id"] != source_id or definition.get("review_status") != "Verified"
                or air_steps(definition, face) != 1 or (unit.get("air_base") or {}).get("kind") != "airbase"):
            raise ValueError("Choose the corresponding reduced ordinary aircraft group based on the map.")
        if tuple(unit["air_base"].get("hex_key") or ()) != unit["hex_key"]:
            raise ValueError("The reduced aircraft must be at its recorded airbase.")
        target_face, name = "front", f"Guards {target}"
        debits = guard_arp_debits(view, definitions, theatre, arp_type, GUARDS_AIR_COSTS.get(target, 2))
    else:
        raise ValueError("Choose a dated Guards conversion.")
    window = view.movement_window()
    if window[2] != GUARDS_PHASES[kind]:
        raise ValueError("Use Soviet Initial Administration for rifles or Initial Air Pool Balancing for aircraft.")
    replacement = definitions.get(target_id, {})
    expected = "Reduced" if target_face == "back" else "Full strength"
    if (replacement.get("review_status") != "Verified"
            or replacement.get("faces", {}).get(target_face, {}).get("status") != expected
            or kind == "air" and air_steps(replacement, target_face) != 2):
        raise ValueError("The Guards replacement needs a verified face with the printed strength.")
    if kind == "ground" and any(other["type_id"] == target_id for other in view.units.values()):
        raise ValueError("This numbered Guards division is already in play.")
    assignment = {key: replacement.get(key) for key in ("front_image", "back_image", "back_appearance", "blank_back_color")}
    validate_assignment(assignment)
    after = {**deepcopy(unit), "type_id": target_id, "name": name, "active_face": target_face,
             "face_assignment": assignment, "image_path": assignment[f"{target_face}_image"]}
    pixmap = face_pixmap(after, view.counter_project_dir)
    changes = [{"unit_id": uid, "before": unit, "after": after}]
    row = {"window": window, "date": [view.turn_state[key] for key in ("year", "month", "half")],
           "kind": kind, "target": target, "historical": historical, "site": list(unit["hex_key"]),
           "debits": debits, "counter_changes": changes, "ruling": ruling.strip()}
    if armour:
        row.update(armour=armour, theatre=nationality_key(theatre), source_status=status)
    append_event(view.action_history, GUARDS_CONVERSION, row, f"{unit['name']} converted to {name}")
    view.apply_combat_counter_snapshots(changes, "after", {uid: pixmap})
    view.history_changed.emit()
    view.stack_changed.emit()
    return row


def guard_arp_debits(view, definitions, theatre, arp_type, cost):
    scope = "allied", "soviet union"
    theatre = nationality_key(theatre)
    models = {f"type {arp_type.lower()}"}
    other_types = set()
    for definition in definitions.values():
        if definition.get("review_status") != "Verified" or nationality_key(definition.get("nationality") or "") != "soviet union":
            continue
        label = nationality_key(definition.get("designation") or "")
        code = (definition.get("aircraft") or {}).get("front", {}).get("aircraft_type_code")
        if code == arp_type:
            models.add(label)
        elif code:
            other_types.add(label)
    models.difference_update(other_types)
    balances = AirReplacements(view).ledger()[0]
    remaining, debits = cost, []
    for pool, stock in sorted(balances.items()):
        if pool[:2] != scope or pool[3] != theatre or pool[4] not in models or stock <= 0:
            continue
        used = min(stock, remaining)
        debits.append({"pool": list(pool), "amount": str(used)})
        remaining -= used
        if not remaining:
            return debits
    quantity = "Two" if cost == 2 else "One"
    raise ValueError(f"{quantity} Type {arp_type} {'ARPs' if cost == 2 else 'ARP'} required in reviewed pools in the selected theatre.")


def formation_candidates(view, recipe):
    spec = SOVIET_FORMATIONS.get(recipe)
    if not spec:
        return {}
    armour = "armour_face_aliases" in spec
    rocket = spec.get("rocket_faces")
    air = AirMission(view)
    definitions = view.load_unit_definitions_lookup()
    candidates = {}
    for uid, unit in view.units.items():
        site, definition = unit["hex_key"], definitions.get(unit["type_id"], {})
        face = view.effective_unit_face(unit)
        if (site is None or unit.get("mission") or unit.get("naval_cargo") or unit.get("entrained")
                or not verified_soviet_ground(definition) or view.campaign_unit_side(definition) != "allied"):
            continue
        if rocket:
            if not formation_source_matches(spec, 0, unit):
                continue
            target_face = rocket[unit["type_id"]]
            source_ratings = definition.get("ground", {}).get(face, {})
            target_ratings = definition.get("ground", {}).get(target_face, {})
            if (definition.get("unit_type") != "Rocket Artillery" or definition.get("back_appearance") != "Printed image"
                    or (source_ratings.get("attack"), source_ratings.get("defense"), source_ratings.get("movement")) != ("3", "1", "12")
                    or (target_ratings.get("attack"), target_ratings.get("defense"), target_ratings.get("movement")) != ("9", "3", "12")):
                continue
            candidates[uid] = unit
            continue
        ratings = definition.get("ground", {}).get(face, {})
        if armour:
            if (site != spec.get("site", site)
                    or (ratings.get("attack"), ratings.get("defense"), ratings.get("movement")) != ("5", "4", "16")):
                continue
            if city_sheet := spec.get("city_sheet"):
                props = view.map_definitions.get(site, {})
                if (site[1] != city_sheet or not details_component_verified(props)
                        or (props.get("settlement") or {}).get("type") not in ("Great City", "Major City")):
                    continue
            if not air.friendly_owned(site, "allied"):
                continue
        elif definition.get("faces", {}).get(face, {}).get("status") != "Full strength":
            continue
        extra = (spec["extra_cavalry"] and definition.get("unit_size") == "Brigade"
                 and definition.get("unit_type") == "Cavalry" and ratings.get("combat_strength") == "2"
                 and ratings.get("movement") == "9")
        if spec["extra_cavalry"] and (site != view.selected_hex_key or site[1] not in ("FB-QF", "FB-RF")):
            continue
        if extra or any(formation_source_matches(spec, index, unit) for index in range(len(spec["sources"]))):
            candidates[uid] = unit
    return candidates


def convert_guards_formation(view, recipe, unit_ids, *, theatre, confirmed, ruling):
    spec = SOVIET_FORMATIONS.get(recipe)
    window = view.movement_window()
    if (not spec or not view.board_records or view.history_blocked() or not confirmed or not ruling.strip()
            or view.turn_state["at_game_turn_start"] or phasing_side(view.turn_state) != "allied"
            or window[2] != GUARDS_PHASES["ground"]):
        raise ValueError("Confirm the dated formation conversion during Soviet Initial Administration.")
    candidates = formation_candidates(view, recipe)
    if len(unit_ids) != len(set(unit_ids)) or any(uid not in candidates for uid in unit_ids):
        raise ValueError("Choose distinct eligible source counters.")
    selected = [candidates[uid] for uid in unit_ids]
    named, extras = [], selected.copy()
    for index in range(len(spec["sources"])):
        matches = [unit for unit in extras if formation_source_matches(spec, index, unit)]
        if len(matches) != 1:
            raise ValueError("Select exactly one of each named source formation.")
        named.append(matches[0])
        extras.remove(matches[0])
    if len(extras) != spec["extra_cavalry"]:
        raise ValueError("Choose the printed number of additional 2–9 Cavalry Brigades.")
    theatre = nationality_key(theatre)
    if not theatre:
        raise ValueError("Choose the receiving ground replacement theatre.")
    definitions = view.load_unit_definitions_lookup()
    changes, pixmaps = [], {}
    for index, before in enumerate(named + extras):
        uid = before["unit_id"]
        after = None
        if index < len(spec["targets"]):
            target, face = formation_target(spec, index, before)
            definition = definitions.get(target, {})
            if spec.get("rocket_faces"):
                after, pixmaps[uid] = flipped_instance(before, view.counter_project_dir)
                if after["active_face"] != face:
                    raise ValueError("Choose the reviewed rocket battalion face.")
                after["name"] = (definition.get("faces", {}).get(face, {}).get("printed_designation")
                                 or definition["designation"])
            else:
                status = "Reduced" if face == "back" else "Full strength"
                ratings = definition.get("ground", {}).get(face, {})
                if (not verified_soviet_ground(definition)
                        or definition.get("faces", {}).get(face, {}).get("status") != status
                        or "armour_face_aliases" in spec
                        and (ratings.get("attack"), ratings.get("defense"), ratings.get("movement")) != spec.get(
                            "target_ratings", ("17", "15", "16"))
                        or any(unit["type_id"] == target for unit in view.units.values())):
                    raise ValueError("The verified formation counter must be available outside play.")
                after = {**deepcopy(before), "type_id": target, "name": definition["designation"], "active_face": face,
                         "image_path": definition[f"{face}_image"]}
                after.pop("face_assignment", None)
                pixmaps[uid] = face_pixmap(after, view.counter_project_dir)
        changes.append({"unit_id": uid, "before": before, "after": after})
    row = {"window": window, "recipe": recipe, "theatre": theatre, "ruling": ruling.strip(),
           "date": [view.turn_state[key] for key in ("year", "month", "half")], "counter_changes": changes}
    append_event(view.action_history, GUARDS_FORMATION, row, spec["label"])
    view.apply_combat_counter_snapshots(changes, "after", pixmaps)
    view.history_changed.emit()
    view.stack_changed.emit()
    return row
