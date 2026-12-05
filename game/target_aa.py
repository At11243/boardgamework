"""Collect reviewed map and counter evidence for Rule 12 target AA."""
from uuid import uuid4

from counters.counter_faces import face_pixmap
from game.ground_special_effects import active_kind
from maps.mapping_fields import details_component_verified
from rules.antiaircraft import HEAVY_AA_MODE, ORGANIC_AA, ORGANIC_AA_DESTROYED, aa_nation, organic_aa
from rules.armour_engineers import HEAVY_AA
from rules.combat_modifiers import printed_hex_fortification
from rules.foundations import to_fraction
from rules.positional_aa import POSITIONAL_AA_TRANSFER, is_positional_aa, positional_aa_points, positional_aa_transfer_compatible
from rules.sides import nationality_key
from rules.supply import supplied_ground_aa
from rules.turn_sequence import phasing_side


def aa_history(view):
    history = view.action_history
    return history["entries"][:history["cursor"]]


def positional_aa_candidates(view, site):
    side = phasing_side(view.turn_state)
    if site not in view.hexes or view.turn_state["at_game_turn_start"] or view.history_blocked() or side not in ("axis", "allied"):
        return {}
    definitions = view.load_unit_definitions_lookup()
    candidates = {}
    for uid, unit in view.units.items():
        if (unit["hex_key"] != site or unit.get("entrained") or unit.get("mission") or unit.get("naval_cargo")
                or unit.get("river_cargo") or view.counter_housed(unit)):
            continue
        definition = definitions.get(unit["type_id"], {})
        face = view.effective_unit_face(unit)
        if (definition.get("review_status") == "Verified" and definition.get("counter_category") == "Ground unit"
                and view.campaign_unit_side(definition, unit) == side and is_positional_aa(definition, face)
                and (printed := positional_aa_points(definition, face))):
            candidates[uid] = unit, printed, positional_aa_points(definition, face, unit)
    return candidates


def transfer_positional_aa(view, site, source_id, recipient_id, points, ruling):
    """R16a 5.A.3.g and 12.A.1.b.v, printed pp25, 85 / PDF pp27, 87."""
    from game.action_history import append_event

    candidates = positional_aa_candidates(view, site)
    if (source_id not in candidates or source_id == recipient_id or not ruling.strip()
            or type(points) is not int or points < 1):
        raise ValueError("Select an available friendly positional battery and whole points to transfer.")
    source, printed, available = candidates[source_id]
    if points > available or recipient_id is None and points == available:
        raise ValueError("Split off fewer points than the battery holds, or combine them with a compatible battery.")
    side = phasing_side(view.turn_state)
    waiting = positional_aa_waiting(view, side)
    if recipient_id is None:
        recipient, prior = None, 0
        recipient_id = uuid4().hex
        allocated = {key: value for key, value in source.items() if key != "opening_entry_id"}
        allocated.update(unit_id=recipient_id, stack_order=1 + max(unit["stack_order"] for unit in view.units.values()
                                                                  if unit["hex_key"] == site))
    else:
        if recipient_id not in candidates:
            raise ValueError("Choose an available positional battery in the same hex.")
        recipient, _, prior = candidates[recipient_id]
        if (not positional_aa_transfer_compatible(source, recipient)
                or (recipient_id in waiting) != (source_id in waiting)):
            raise ValueError("Combine matching batteries with the same face, supply, movement and activation conditions.")
        allocated = {**recipient}
    allocated["positional_aa_points"] = prior + points
    changes = [
        {"unit_id": source_id, "before": source, "after": {**source, "positional_aa_points": available - points}
         if available > points else None},
        {"unit_id": recipient_id, "before": recipient, "after": allocated},
    ]
    pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
               for change in changes if change["after"] is not None}
    append_event(view.action_history, POSITIONAL_AA_TRANSFER, {
        "window": view.movement_window(), "site": list(site), "side": side, "amount": points,
        "printed_points": printed, "ruling": ruling.strip(), "counter_changes": changes,
    }, f"Redistributed {points} positional AA points · {view.mapped_hex_reference(site)}")
    view.apply_combat_counter_snapshots(changes, "after", pixmaps)
    view.stack_changed.emit()
    view.history_changed.emit()


def modes_in_entry(entry):
    row = entry.get("payload")
    if not isinstance(row, dict):
        return None, {}
    if entry["kind"] == HEAVY_AA_MODE:
        return tuple(row["window"][:2]), {row["unit_id"]: row["mode"]}
    defense = row.get("defense")
    if isinstance(defense, dict) and defense.get("aa_fire"):
        return tuple(row["window"][:2]), dict.fromkeys(defense["aa_fire"]["firing_heavy"], "AA")
    if route := (row.get("return_aa") or row.get("outbound_aa")):
        return tuple(row["window"][:2]), dict.fromkeys(
            (uid for contact in route["contacts"] for uid in contact["fire"]["firing_heavy"]), "AA")
    if entry["kind"] in ("combat_losses", "combat_retreat", "combat_advance", "combat_completion", "combat_decisive", "combat_stavka") and row.get("before_turn"):
        state = row["before_turn"]
        factors = (row.get("chart") or {}).get("factors") or {}
        return (state["game_turn"], state["player_turn_index"]), dict.fromkeys(factors.get("heavy_aa", ()), "AT")
    return None, {}


def mode_states(entries, turn):
    result = {}
    for entry in entries:
        stamp, modes = modes_in_entry(entry)
        if stamp == tuple(turn):
            result.update(modes)
    return result


def validate_mode_history(entries):
    seen = {}
    for entry in entries:
        stamp, modes = modes_in_entry(entry)
        for uid, mode in modes.items():
            if seen.setdefault((stamp, uid), mode) != mode:
                raise ValueError("Heavy AA must retain its AA or AT deployment for the rest of the Player Turn.")


def heavy_aa_combat_fire(entries, turn):
    fired = set()
    for entry in entries:
        row = entry.get("payload")
        if not isinstance(row, dict):
            continue
        window = row.get("window", [])
        if len(window) == 3 and window[:2] == turn and window[2] == "combat_cas_and_carpet_bombing":
            defense = row.get("defense")
            if isinstance(defense, dict):
                fired.update((defense.get("aa_fire") or {}).get("firing_heavy", []))
    return fired


def aa_unit_type(definition, face):
    name = active_kind(definition, face) or ""
    ground = definition.get("ground", {}).get(face, {})
    descriptors = ground.get("descriptors") or definition.get("faces", {}).get(face, {}).get("descriptors") or ()
    positional = is_positional_aa(definition, face)
    heavy = name in HEAVY_AA or ("Heavy" in descriptors or "Heavy" in name) and ("Antiaircraft" in name or " AA" in name)
    return ground, positional, heavy


def mode_candidates(view, site, side):
    definitions = view.load_unit_definitions_lookup()
    result = {}
    for uid, unit in view.units.items():
        if unit["hex_key"] != site:
            continue
        definition = definitions.get(unit["type_id"], {})
        if (definition.get("review_status") == "Verified" and view.campaign_unit_side(definition, unit) == side
                and aa_unit_type(definition, view.effective_unit_face(unit))[2]
                and not aa_unit_type(definition, view.effective_unit_face(unit))[1]):
            result[uid] = unit["name"]
    return result


def assign_heavy_aa(view, site, uid, side, mode, ruling):
    from game.action_history import append_event

    window = view.movement_window()
    if (mode not in ("AA", "AT") or not ruling.strip() or view.history_blocked()
            or uid not in mode_candidates(view, site, side)):
        raise ValueError("Choose a reviewed mobile Heavy AA unit and record its deployment.")
    if mode_states(aa_history(view), window[:2]).get(uid):
        raise ValueError("This Heavy AA unit already deployed for this Player Turn.")
    append_event(view.action_history, HEAVY_AA_MODE, {"window": window, "site": list(site), "unit_id": uid,
                                                    "side": side, "mode": mode, "ruling": ruling.strip()},
                 f"{view.units[uid]['name']} · Heavy AA in {mode} mode")
    view.history_changed.emit()


def last_position_changes(entries):
    from game.action_history import counter_changes
    from rules.turn_handoff import player_window

    turn, changed = None, {}
    for entry in entries:
        row = entry.get("payload")
        if not isinstance(row, dict):
            row = {}
        if entry["kind"] == "turn_advance":
            turn = player_window(row["after_turn"])
        if entry["kind"] == POSITIONAL_AA_TRANSFER:
            source, recipient = row["counter_changes"]
            if recipient["before"] is None and source["unit_id"] in changed:
                changed[recipient["unit_id"]] = changed[source["unit_id"]]
        for change in counter_changes(entry):
            before, after = change.get("before"), change.get("after")
            if before and after and before["hex_key"] != after["hex_key"]:
                move = after.get("ground_movement") or {}
                stamp = row.get("window", [])[:2] or move.get("window", [])[:2] or turn
                if stamp:
                    changed[change["unit_id"]] = tuple(stamp)
    return changed


def positional_aa_waiting(view, side, entries=None):
    if side not in view.turn_state["side_order"]:
        return set()
    window = view.movement_window()
    index = view.turn_state["side_order"].index(side)
    last_initial = window[0] - int(window[1] < index), index
    moved = last_position_changes(aa_history(view) if entries is None else entries)
    return {uid for uid, stamp in moved.items() if stamp >= last_initial}


def positional_aa_site(view, site, side, *, kinds=None):
    from game.airbases import recorded_airbase

    if kinds is None:
        definitions = view.load_unit_definitions_lookup()
        kinds = {active_kind(definition, view.effective_unit_face(unit)) or ""
                 for unit in view.units.values() if unit["hex_key"] == site
                 and (definition := definitions.get(unit["type_id"], {})).get("review_status") == "Verified"
                 and view.campaign_unit_side(definition, unit) == side}
    props = view.map_definitions.get(site, {})
    reviewed = details_component_verified(props)
    settlement = (props.get("settlement") or {}).get("type") if reviewed else None
    port = (props.get("port") or {}).get("type") if props.get("port_component_verification_source") else None
    airbase = recorded_airbase(view, site)
    if (settlement in ("Great City", "Major City", "Small City", "Large Town", "Small Town")
            or port in ("Great Port", "Large Port", "General Port", "Small Port")
            or airbase and not airbase.get("removed")
            or kinds & {"Supply Terminal", "ST", "Rail Marshalling Yard", "Naval Base", "Dockyard", "Shipyard", "Special Target"}
            or any("Factory" in kind or "Refinery" in kind or "Oil Field" in kind or "Oilfield" in kind
                   or kind in ("Oil Facility", "Synthetic Oil Plant") for kind in kinds)):
        return True
    if reviewed and (printed_hex_fortification(props) or props.get("port_fortification") == "Present"
                     or any(edge.get("bridge") == "Present" or edge.get("fortification") == "Present"
                            for edge in (props.get("hexsides") or {}).values() if edge)):
        return True
    if any(kind.endswith("HQ") for kind in kinds) and view.get_hex_ezoi_level(site, side) == "None":
        return True
    return False if reviewed else None


def organic_assets(props, kinds):
    settlement = (props.get("settlement") or {}).get("type") if details_component_verified(props) else None
    port = (props.get("port") or {}).get("type") if props.get("port_component_verification_source") else None
    assets = [feature for feature in (settlement, port) if feature in ORGANIC_AA]
    if any("Oilfield" in kind or "Oil Field" in kind or "Refinery" in kind or kind in ("Oil Facility", "Synthetic Oil Plant") for kind in kinds):
        assets.append("Oil Facility")
    if any("Factory" in kind for kind in kinds):
        assets.append("Factory")
    if "Shipyard" in kinds:
        assets.append("Shipyard")
    if kinds & {"Dockyard", "Naval Dockyard", "Naval dockyard"}:
        assets.append("Dockyard")
    elif kinds & {"Naval Base", "Naval base"}:
        assets.append("Naval Base")
    return assets


def organic_recovery_limit(entries, site, side, game_turn):
    from rules.resources import ownership_changes

    destroyed, regained, turn = False, None, None
    for entry in entries:
        kind, row = entry["kind"], entry.get("payload")
        if kind == "turn_advance":
            turn = row["after_turn"]["game_turn"]
        elif isinstance(row, dict) and row.get("window"):
            turn = row["window"][0]
        elif isinstance(row, dict) and row.get("before_turn"):
            turn = row["before_turn"]["game_turn"]
        wreck = row if kind == ORGANIC_AA_DESTROYED else (
            row.get("organic_defence") if isinstance(row, dict) and row.get("organic_destroyed") else None)
        if wreck and wreck["side"] == side and tuple(wreck["site"]) == site:
            destroyed, regained = True, None
        if destroyed:
            for change in ownership_changes(entry):
                if tuple(change["key"]) == site and change.get("before") != change["after"]:
                    regained = turn if change["after"] == side else None
    if not destroyed:
        return None
    return max(0, game_turn - regained) if regained is not None else 0


def organic_aa_strength(view, site, side, *, entries=None, definitions=None, kinds=None, review_occupied=False):
    """Use the same controlled-site chart ratings and recovery for ground and air defence."""
    if view.hexes.get(site, {}).get("owner_side") != side:
        return None, ()
    props = view.map_definitions.get(site, {})
    if kinds is None:
        from counters.counter_state import stack_ids

        kinds = set()
        for uid in stack_ids(view.units, site):
            unit = view.units[uid]
            if definitions is None:
                definitions = view.load_unit_definitions_lookup()
            definition = definitions.get(unit["type_id"], {})
            if definition.get("review_status") == "Verified" and view.campaign_unit_side(definition, unit) == side:
                kinds.add(active_kind(definition, view.effective_unit_face(unit)) or "")
    features = organic_assets(props, kinds)
    unknown = []
    if (props.get("port") or {}).get("facilities") == "Present" and not set(features) & {"Naval Base", "Dockyard", "Shipyard"}:
        unknown.append("Naval Base (Dockyard)")
    if not features:
        return None, tuple(unknown)
    nation = view.starting_nationality(site)
    if not nation:
        return None, tuple([*unknown, *features])
    if view.campaign_unit_side({"nationality": nation}) != side:
        return None, tuple([*unknown, *features]) if review_occupied else ()
    state = view.turn_state
    calendar = (state["year"], state["month"], state["half"])
    nation = aa_nation(nation)
    assets = {}
    for feature in features:
        points = organic_aa(feature, nation, calendar)
        if points is None:
            unknown.append(feature)
        elif points:
            assets[feature] = points
    if not assets:
        return None, tuple(unknown)
    window = view.movement_window()
    limit = organic_recovery_limit(aa_history(view) if entries is None else entries, site, side, window[0])
    return {"site": list(site), "side": side, "nation": nation, "calendar": list(calendar),
            "assets": assets, "recovery_limit": limit}, tuple(unknown)


def record_organic_destruction(view, site, side, ruling):
    from game.action_history import append_event

    nation = view.starting_nationality(site)
    state = view.turn_state
    calendar = state["year"], state["month"], state["half"]
    props = view.map_definitions.get(site, {})
    definitions = view.load_unit_definitions_lookup()
    kinds = {active_kind(definition, view.effective_unit_face(unit)) or "" for unit in view.units.values()
             if unit["hex_key"] == site and (definition := definitions.get(unit["type_id"], {})).get("review_status") == "Verified"
             and view.campaign_unit_side(definition, unit) == side}
    assets = {feature: organic_aa(feature, aa_nation(nation), calendar) for feature in organic_assets(props, kinds)}
    if (view.history_blocked() or site not in view.hexes or not ruling.strip() or not nation
            or view.campaign_unit_side({"nationality": nation}) != side or not any(assets.values())):
        raise ValueError("Select the printed nation's hex with reviewed organic AA and describe how it was destroyed.")
    if organic_recovery_limit(aa_history(view), site, side, state["game_turn"]) == 0:
        raise ValueError("The recorded organic AA at this hex has no restored points to destroy.")
    row = {"window": view.movement_window(), "site": list(site), "side": side, "nation": aa_nation(nation),
           "calendar": list(calendar), "assets": {feature: points for feature, points in assets.items() if points},
           "ruling": ruling.strip()}
    append_event(view.action_history, ORGANIC_AA_DESTROYED, row, f"{view.mapped_hex_reference(site)} · Organic AA destroyed")
    view.history_changed.emit()


def bai_area(view, site):
    return (site, *sorted({neighbor for neighbor, _ in view.movement_neighbors(site, {})} - {site}))


def bai_fire(view, site, side, *, night=False, extra_drm=0):
    return multi_hex_fire(view, site, side, bai_area(view, site), 7, "bai", night=night, extra_drm=extra_drm)


def multi_hex_fire(view, site, side, area, divisor, mission, *, night=False, determined=False, extra_drm=0):
    zone = land_fire(view, site, side, "Operational bombing", night=night, determined=determined, extra_drm=extra_drm)
    zone.update(mission=mission, divisor=divisor, sources=[], unconfirmed_organic=[])
    for index, key in enumerate(area):
        surface = view.map_definitions.get(key, {}).get("surface")
        if surface == "Water":
            continue
        if surface not in ("Land", "Mixed land/water"):
            raise ValueError("Review land or sea classification at the firing sites before calculating AA.")
        local = land_fire(view, key, side, "Operational bombing", night=night, reviewed_static=mission == "bridge")
        for source in local["sources"]:
            identity = f"{index}:{source['id']}" if source["class"] == "organic" else source["id"]
            zone["sources"].append({**source, "id": identity, "static": local["static"],
                                    "german_radar_area": local["german_radar_area"]})
        zone["unconfirmed_organic"].extend(f"{view.mapped_hex_reference(key)} · {kind}" for kind in local["unconfirmed_organic"])
    return zone


def land_fire(view, site, side, label, *, attack=None, night=False, determined=False, extra_drm=0, reviewed_static=False):
    if label == "BAI":
        if determined:
            raise ValueError("Use the ordinary area-AA procedure for land interdiction.")
        return bai_fire(view, site, side, night=night, extra_drm=extra_drm)
    enemy = "allied" if side == "axis" else "axis"
    state = view.turn_state
    window = view.movement_window()[:2]
    classes = {"Daylight oil bombing": "strategic", "Carpet bombing": "carpet", "CAS": "cas"}
    mission = classes.get(label, "operational")
    definitions = view.load_unit_definitions_lookup()
    head_on = mission == "cas" and side != phasing_side(state) and attack is not None
    involved = set(attack["attacker_ids"]) if head_on else set(view.units)
    origins = {view.units[uid]["hex_key"] for uid in involved if uid in view.units} if head_on else {site}
    history = aa_history(view)
    modes = mode_states(history, window)
    waiting = positional_aa_waiting(view, enemy, history)
    props = view.map_definitions.get(site, {})
    port = (props.get("port") or {}).get("type") if props.get("port_component_verification_source") else None
    local_units = {uid: definitions.get(unit["type_id"], {}) for uid, unit in view.units.items() if unit["hex_key"] == site}
    kinds = {active_kind(definition, view.effective_unit_face(view.units[uid])) or "" for uid, definition in local_units.items()
             if definition.get("review_status") == "Verified" and view.campaign_unit_side(definition, view.units[uid]) == enemy}
    assets = organic_assets(props, kinds)
    eligible_position = not head_on and (reviewed_static or positional_aa_site(view, site, enemy, kinds=kinds))
    static = not head_on and bool(eligible_position or assets or label in ("Airbase attack", "Daylight oil bombing")
                                 or "Depot" in kinds)
    nation = view.starting_nationality(site)
    sources = []
    organic, organic_unknown = (None, ()) if head_on else organic_aa_strength(
        view, site, enemy, entries=history, kinds=kinds, review_occupied=True)
    if organic:
        remaining = organic["recovery_limit"]
        for feature, points in organic["assets"].items():
            if remaining is not None:
                points = min(remaining, points)
                remaining -= points
            if points:
                sources.append({"id": feature, "class": "organic", "nation": organic["nation"],
                                "points": str(points), "heavy": str(points)})
    for uid in sorted(involved & view.units.keys()):
        unit = view.units[uid]
        if unit["hex_key"] not in origins or unit.get("mission") or unit.get("naval_cargo"):
            continue
        definition = definitions.get(unit["type_id"], {})
        if (definition.get("review_status") != "Verified" or definition.get("counter_category") not in ("Ground unit", "Marker")
                or view.campaign_unit_side(definition, unit) != enemy):
            continue
        face = view.effective_unit_face(unit)
        ground, positional, heavy = aa_unit_type(definition, face)
        rating = positional_aa_points(definition, face, unit) if positional else ground.get("antiaircraft")
        if (rating in (None, "", "N/A", "Unknown") or heavy and not positional and modes.get(uid) == "AT"
                or positional and (not eligible_position or uid in waiting)):
            continue
        points = supplied_ground_aa(rating, view.ground_supply_status(unit))
        if points:
            sources.append({"id": uid, "class": "positional" if positional else "heavy_mobile" if heavy else "light",
                            "nation": aa_nation(definition.get("nationality")), "points": str(points),
                            "heavy": str(points if heavy else 0)})
    evidence = {"mission": mission, "year": state["year"], "month": state["month"], "night": night, "static": static,
            "side": enemy, "german_radar_area": nationality_key(nation or "") == "germany"
            or nationality_key((props.get("settlement") or {}).get("name") or "") in ("ploiesti", "ploiești"),
            "divisor": max(1, len(origins)), "extra_drm": extra_drm, "determined": determined, "sources": sources,
            "unconfirmed_organic": list(organic_unknown), "firing_heavy": []}
    if label == "Port bombing" and port:
        combine_port_aa(view, site, side, evidence)
    return evidence


def combine_port_aa(view, site, side, evidence):
    from game.naval_air_strike import NavalAirStrike
    from game.naval_task_groups import NavalTaskGroups

    enemy = evidence["side"]
    groups = NavalTaskGroups(view).states()
    definitions = view.load_unit_definitions_lookup()
    docked = []
    for uid, unit in view.units.items():
        if unit["hex_key"] != site or unit.get("naval_cargo"):
            continue
        definition = definitions.get(unit["type_id"], {})
        if definition.get("counter_category") != "Naval unit" or view.campaign_unit_side(definition, unit) != enemy:
            continue
        if gid := unit.get("naval_task_group"):
            group = groups.get(gid, {})
            if not group.get("port") or uid not in group["members"]:
                continue
        face = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
        if face.get("ship_type") in ("SSF", "SUB"):
            continue
        docked.append(uid)
    if docked:
        ships = NavalAirStrike(view).naval_fire({"members": docked, "port": True, "site": list(site)},
                                                side, {}, torpedo=False, ice=None)
        evidence.update(port=True, nem=ships["nem"], naval_radar=ships["naval_radar"])
        evidence["sources"].extend(ships["sources"])
