"""Verified national movement exceptions for R16a 17.C.10.l.vi."""

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.combat_retreat import CombatRetreatPlan
from game.ground_special_effects import active_kind
from maps.mapping_fields import details_component_verified, verified_arrival_land
from rules.movement import classify_campaign_movement, ground_unit_is_commando
from rules.partisans import is_soviet_partisan
from rules.ground_reconnaissance import GROUND_RECCE
from rules.sides import nationality_key
from rules.soviet_special_units import (SAPPER_ARMIES, SPECIAL_FORCES_STRANDED, SOVIET_NAMES, SOVIET_SPECIAL_ACTION,
                                       is_dovator, is_omsbon, verified_soviet_ground)
from rules.turn_sequence import pending_ground_attacks, phasing_side
from rules.foundations import effective_option
from rules.airborne import ground_airborne_markings, landing_disrupted


def soviet_partisan(view, unit, definition):
    return is_soviet_partisan(unit["type_id"], definition, view.effective_unit_face(unit))


def special_forces(view, unit, definition):
    return ground_unit_is_commando(*ground_airborne_markings(definition, view.effective_unit_face(unit)))


def require_sapper_city_proximity(view, phase):
    """The February II Sapper Armies must end movement by a Soviet city (Soviet OB p47)."""
    if phase not in ("movement_ground_and_air", "reaction_movement", "pursuit_movement"):
        return
    window = view.movement_window()
    sapper_moves = [unit for unit in view.units.values() if unit["type_id"] in SAPPER_ARMIES and unit["hex_key"] is not None
                   and unit.get("ground_movement", {}).get("window") == window]
    if not sapper_moves:
        return
    definitions = view.load_unit_definitions_lookup()

    def soviet_city(site):
        props = view.map_definitions.get(site, {})
        return (details_component_verified(props) and verified_arrival_land(props)
                and (props.get("settlement") or {}).get("type") in ("Great City", "Major City")
                and nationality_key(props.get("starting_nation") or "") in SOVIET_NAMES)

    for unit in sapper_moves:
        if verified_soviet_ground(definitions.get(unit["type_id"], {})) and not any(
                soviet_city(site) for site in view.hex_distances((unit["hex_key"],), 3)):
            raise ValueError(f"{unit['name']} must end movement within three hexes of a Soviet Great or Major City "
                             "(Soviet OB v1.7 p47).")


def finish_stranded_special_forces(view, phase):
    """Special Forces cannot end Movement or Pursuit with enemies, R16a 14.C.2.e."""
    from game.turn_handoff import airborne_before_return

    if phase not in ("movement_ground_and_air", "pursuit_movement"):
        return
    side = phasing_side(view.turn_state)
    enemy = "allied" if side == "axis" else "axis"
    definitions = view.load_unit_definitions_lookup()
    actors = []
    opponents = {}
    for uid, unit in view.units.items():
        site = unit["hex_key"]
        definition = definitions.get(unit["type_id"], {})
        if site is None or definition.get("review_status") != "Verified":
            continue
        allegiance = view.campaign_unit_side(definition, unit)
        category = definition.get("counter_category")
        if (allegiance == side and category == "Ground unit" and special_forces(view, unit, definition)
                and not unit.get("mission")):
            actors.append(unit)
        elif allegiance == enemy and category in ("Ground unit", "Air unit", "Naval unit"):
            opponents.setdefault(site, []).append(uid)
    if not any(unit["hex_key"] in opponents for unit in actors):
        return
    airborne = airborne_before_return(view)
    opposing = {site: sorted(set(ids) - airborne) for site, ids in opponents.items() if set(ids) - airborne}
    changes, contacts = [], {}
    for unit in actors:
        uid, site = unit["unit_id"], unit["hex_key"]
        if site not in opposing:
            continue
        if not unit.get("entrained") and not view.overrun_movement_ended(unit):
            if phase == "pursuit_movement" and view.pursuit_allowance_for_unit(unit)["status"] == "insufficient_information":
                raise ValueError(f"Review the Pursuit allowance for {unit['name']} before advancing.")
            unknown = {}
            exits = view.calculate_movement_routes(unit, unknown=unknown)
            if exits.keys() - opposing.keys() - {site}:
                raise ValueError(f"Move {unit['name']} to a hex free of enemy units before advancing.")
            if unknown.keys() - opposing.keys() - {site}:
                raise ValueError(f"Review possible exits for {unit['name']} before advancing.")
        if unit.get("entrained"):
            raise ValueError(f"Resolve rail withdrawal for {unit['name']} before advancing.")
        contacts[uid] = opposing[site]
        changes.append({"unit_id": uid, "before": unit, "after": None})
    if changes:
        append_event(view.action_history, SPECIAL_FORCES_STRANDED, {
            "window": view.movement_window(), "side": side, "contacts": contacts, "counter_changes": changes,
            "ruling": "R16a 14.C.2.e, printed p102 / PDF p104. No legal exit from enemy-occupied hex.",
        }, f"Eliminated {len(changes)} Special Forces counter(s) stranded with enemy units")
        view.apply_combat_counter_snapshots(changes, "after", {})
        view.stack_changed.emit()


def omsbon_support(view, site, definitions, units):
    return any(unit["hex_key"] == site and not unit.get("naval_cargo") and not unit.get("mission")
               and is_omsbon(definitions.get(unit["type_id"], {}))
               and view.campaign_unit_side(definitions[unit["type_id"]]) == "allied" for unit in units.values())


def partisan_zone(view, site, definitions, units):
    """Check standard ground APZOI sources and terrain that blocks projection."""
    adjacent = dict(view.movement_neighbors(site, {}))
    adjacent[site] = None
    props = view.map_definitions.get(site, {})
    for unit in units.values():
        origin = unit["hex_key"]
        if origin not in adjacent or unit.get("mission") or unit.get("naval_cargo"):
            continue
        definition = definitions.get(unit["type_id"], {})
        if definition.get("review_status") != "Verified" or view.campaign_unit_side(definition) != "axis":
            continue
        face = view.effective_unit_face(unit)
        kind = (active_kind(definition, face) or "").casefold()
        positional = kind.startswith("positional") and (" aa" in kind or "antiaircraft" in kind)
        if positional:
            origin_props = view.map_definitions.get(origin, {})
            settlement = (origin_props.get("settlement") or {}).get("type")
            port = (origin_props.get("port") or {}).get("type")
            co_located = [(active_kind(definitions.get(other["type_id"], {}), view.effective_unit_face(other)) or "").casefold()
                          for other in units.values() if other["hex_key"] == origin and other is not unit]
            positional = (settlement in ("Great City", "Major City", "Small City")
                          or bool(port and port not in ("None", "Unknown"))
                          or any(label in ("st", "qm", "supply terminal", "quartermaster", "airbase", "airfield")
                                 for label in co_located))
        if not positional and kind not in ("security", "political police", "border", "border guard", "border guards"):
            continue
        if view.ground_supply_status(unit) in ("U1", "U2", "U3"):
            continue
        edge = (props.get("hexsides") or {}).get(str(adjacent[origin]), {})
        if edge.get("high_mountain") != "Present":
            return True
    return False


def occupied_passage(view, unit, origin, destination, definitions, enemies, mode, units):
    """Return whether the enemy-occupied destination is a transit-only hex."""
    if destination not in enemies or mode not in ("Tactical", "Operational", "Pursuit", "Reaction"):
        return False
    definition = definitions.get(unit["type_id"], {})
    side = view.campaign_unit_side(definition)
    if special_forces(view, unit, definition):
        return mode != "Reaction"
    if disrupted_airborne_passage(view, destination, side, definitions, units):
        return True
    if side != "allied":
        return False
    if is_dovator(definition):
        found = False
        for other in units.values():
            if other["hex_key"] != destination or other.get("mission") or other.get("naval_cargo"):
                continue
            identity = definitions.get(other["type_id"], {})
            side = view.campaign_unit_side(identity)
            if side == "allied" or identity.get("counter_category") in ("Air unit", "Naval unit", "Marker"):
                continue
            if side != "axis" or identity.get("review_status") != "Verified" or identity.get("counter_category") != "Ground unit":
                return False
            info = classify_campaign_movement(identity, other, active_face=view.effective_unit_face(other))
            if info["status"] != "allowed" or info["value"]["is_motorised"] or info["value"]["is_semi_motorised"]:
                return False
            found = True
        return found
    if mode == "Tactical" and soviet_partisan(view, unit, definition):
        supported = omsbon_support(view, origin, definitions, units)
        return (supported or not partisan_zone(view, destination, definitions, units)) and (
            view.get_hex_ezoi_level(destination, "allied", units=units) in ("None", "Reduced")
        )
    return False


def disrupted_airborne_passage(view, site, side, definitions, units):
    """R16a 10.N.4.c.v. Every opposing ground occupant must be disrupted."""
    if side not in ("axis", "allied"):
        return False
    opponents = []
    for unit in units.values():
        if unit["hex_key"] != site or unit.get("mission") or unit.get("naval_cargo"):
            continue
        definition = definitions.get(unit["type_id"], {})
        if definition.get("counter_category") in ("Air unit", "Naval unit", "Marker"):
            continue
        allegiance = view.campaign_unit_side(definition)
        if allegiance == side:
            continue
        if (allegiance not in ("axis", "allied") or definition.get("review_status") != "Verified"
                or definition.get("counter_category") != "Ground unit"):
            return False
        opponents.append(unit)
    return bool(opponents) and all(landing_disrupted(unit, view.movement_window()) for unit in opponents)


def special_action_entries(view):
    history = view.action_history
    return [entry["payload"] for entry in history["entries"][:history["cursor"]] if entry["kind"] == SOVIET_SPECIAL_ACTION]


def special_action(view, destination, *, recon, confirmed, ruling, base_drm=0, manual_faces=None):
    if (not view.board_records or view.history_blocked() or not confirmed or not ruling.strip()
            or (unit := view.units.get(view.selected_unit_id)) is None or unit["hex_key"] is None
            or unit.get("mission") or unit.get("naval_cargo")):
        raise ValueError("Select a verified deployed special unit and confirm the action and evidence.")
    definitions = view.load_unit_definitions_lookup()
    definition = definitions.get(unit["type_id"], {})
    if view.campaign_unit_side(definition) != "allied" or not (is_dovator(definition) or is_omsbon(definition)):
        raise ValueError("Select a verified Soviet OMSBON or Dovator counter.")
    uid, site = unit["unit_id"], unit["hex_key"]
    window = view.movement_window()
    if destination not in dict(view.movement_neighbors(site, {})):
        raise ValueError("Select an immediately adjacent hex.")
    row = {"window": window, "unit_id": uid, "site": list(site), "destination": list(destination),
           "ruling": ruling.strip(), "counter_changes": []}
    pixmaps = {}
    if recon:
        if (not is_dovator(definition) or window[2] != "movement_ground_and_air"
                or phasing_side(view.turn_state) != "allied"):
            raise ValueError("Dovator spots adjacent stacks during Soviet Ground Movement.")
        if effective_option(view.turn_state["rules_profile"]["options"], "fog_of_war") == "off":
            raise ValueError("Select a Fog of War mode before using the ground spotting rule.")
        allowance, mode = view.counter_movement_allowance(unit)
        if mode != "Tactical" or allowance - view.movement_points_spent(unit) < 2:
            raise ValueError("Dovator must finish Tactical Movement with at least 2 MPs remaining.")
        if destination not in view.enemy_ground_hexes("allied", definitions):
            raise ValueError("Choose an adjacent enemy ground stack to spot.")
        if any(item["operation"] == "recon" and item["unit_id"] == uid and item["window"][:2] == window[:2]
               for item in special_action_entries(view)):
            raise ValueError("Dovator has already spotted one hex this Player Turn.")
        from game.stack_reveal import build_reveal, ground_spotting_used
        if ground_spotting_used(view, uid):
            raise ValueError("Dovator has already spotted one hex this Player Turn.")
        row["operation"] = "recon"
        row.update(build_reveal(view, destination, "ASE", manual_faces=manual_faces), spotters=[uid])
        description = f"{unit['name']} spotted an enemy stack at {view.mapped_hex_reference(destination)}"
    else:
        attack = next((attack for attack in pending_ground_attacks(view.turn_state) if tuple(attack["target_hex"]) == site), None)
        if not attack:
            raise ValueError("Select a special unit defending the target of a pending declared attack.")
        attack_id = attack["attack_id"]
        if any(item.get("attack_id") == attack_id and item["unit_id"] == uid for item in special_action_entries(view)):
            raise ValueError("This unit already attempted retreat before this combat.")
        entries = view.action_history["entries"][:view.action_history["cursor"]]
        if any((entry["kind"] in ("combat_losses", "combat_retreat", "combat_decisive", "combat_stavka", GROUND_RECCE)
                and entry["payload"].get("attack_id") == attack_id)
               or (entry["kind"] == "attack_result" and entry["payload"].get("target_hex") == list(site)
                   and set(entry["payload"].get("attacker_ids", ())) == set(attack["attacker_ids"]))
               for entry in entries):
            raise ValueError("Retreat before combat must be reviewed before contested reconnaissance or the ground CRT.")
        _, side, _, defenders = view.combat_retreat_context(attack_id)
        if side != "allied" or uid not in defenders:
            raise ValueError("Only an eligible defending Soviet unit can retreat before this attack.")
        plan = CombatRetreatPlan(view, attack_id, site, side, definitions, [uid])
        choice = next((choice for choice in plan.choices(uid) if choice.destination == destination and not choice.continues
                       and choice.effect in ("retreat", "commando retreat")), None)
        if choice is None:
            raise ValueError("Select a legal one-hex retreat that avoids casualties and overstacking.")
        row.update(operation="dovator_retreat" if is_dovator(definition) else "omsbon_retreat", attack_id=attack_id)
        success = True
        if is_omsbon(definition):
            if type(base_drm) is not int:
                raise ValueError("Review the other Success Table modifiers before rolling.")
            roll = view.dice_service.roll("1D10", manual_faces=manual_faces, purpose="OMSBON retreat before combat")
            modifier = base_drm + 1
            success = roll["value"] + modifier >= 7
            row.update(roll=roll, base_drm=base_drm, modifier=modifier)
        if success:
            plan.choose(uid, choice)
            after = plan.units[uid]
            pixmaps[uid] = face_pixmap(after, view.counter_project_dir)
            row["counter_changes"] = [{"unit_id": uid, "before": unit, "after": after}]
        row["success"] = success
        description = f"{unit['name']} {'retreated before combat' if success else 'failed to retreat before combat'}"
    append_event(view.action_history, SOVIET_SPECIAL_ACTION, row, description)
    view.apply_combat_counter_snapshots(row["counter_changes"], "after", pixmaps)
    view.stack_changed.emit()
    view.history_changed.emit()
    view.viewport().update()
    return row
