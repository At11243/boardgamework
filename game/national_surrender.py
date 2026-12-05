"""Review and apply R16a 19.B national decisions against the live campaign."""

from collections import defaultdict

from counters.counter_faces import face_pixmap
from game.action_history import append_event, counter_changes, ownership_changes
from game.national_supply import FINNISH_SOURCES
from game.naval_task_groups import NavalTaskGroups
from maps.mapping_fields import terrain_component_verified
from rules.combat_odds import printed_ground_strength
from rules.national_surrender import (COUNTRY_TERMS, FINNISH_TERRITORIAL_DECISIONS, GOVERNMENT_SETTLEMENTS, NATIONAL_SURRENDER, SURRENDER_RESULTS,
                                      finnish_armistice_evidence, finnish_internment,
                                      national_terms, naval_disposition, validate_government_history)
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side


OPPONENT = {"axis": "allied", "allied": "axis"}
HOSTILE_ACTIONS = {"ground_overrun", "combat_decisive", "combat_stavka", "combat_retreat", "combat_advance", "airborne_assault_result"}
SOVIET_NAMES = {"soviet union", "ussr", "soviet", "the soviet union"}
WESTERN_NAMES = {"great britain", "britain", "united kingdom", "british", "british empire", "united states",
                 "uk", "american", "usa", "us", "united states of america", "canada", "canadian", "australia", "australian",
                 "new zealand", "new zealander", "south africa", "india", "commonwealth", "free french",
                 "france (free french)", "free polish", "free norwegian", "free greek"}


def entries(view):
    return view.action_history["entries"][:view.action_history["cursor"]]


def seat_status(view):
    return validate_government_history(entries(view))


def hostile_capture(view, origin, side):
    current = view.movement_window()[:2]
    definitions = view.load_unit_definitions_lookup()
    for entry in reversed(entries(view)):
        if entry["kind"] not in HOSTILE_ACTIONS:
            continue
        row = entry["payload"]
        turn = row.get("before_turn")
        window = [turn["game_turn"], turn["player_turn_index"]] if turn else row["window"][:2]
        if window != current:
            continue
        if any(tuple(item["key"]) == origin and item["after"] == OPPONENT[side] for item in ownership_changes(entry)):
            return entry["action_id"]
        if turn:
            attack = next((item for item in turn["declared_attacks"] if item["attack_id"] == row.get("attack_id")), {})
            if tuple(attack.get("target_hex", ())) == origin and row.get("result") in ("DR", "DD", "DE", "DA"):
                defenders = [item for item in counter_changes(entry)
                             if item["before"] and tuple(item["before"]["hex_key"] or ()) == origin
                             and view.campaign_unit_side(definitions.get(item["before"]["type_id"], {})) == side]
                if defenders and all(not item["after"] or tuple(item["after"]["hex_key"] or ()) != origin
                                     for item in defenders):
                    return entry["action_id"]
    return None


def unit_nation(definition):
    return nationality_key(definition.get("nationality") or "")


def interned_naval_replacements(view):
    definitions = view.load_unit_definitions_lookup()
    return {unit["unit_id"]: unit for entry in entries(view) if finnish_internment(entry)
            for item in entry["payload"]["counter_changes"] if (unit := item["before"])
            and unit["unit_id"] not in view.units and definitions.get(unit["type_id"], {}).get("counter_category") == "Naval unit"}


def german_armistice_forces(view, sites):
    definitions = view.load_unit_definitions_lookup()
    return {uid: unit for uid, unit in view.units.items() if unit["hex_key"] in sites and not unit.get("naval_owner")
            and unit_nation(definitions.get(unit["type_id"], {})) == "germany"
            and definitions[unit["type_id"]].get("counter_category") in ("Ground unit", "Air unit", "Naval unit")}


def reviewed_country_terms(view, label, policy, sites, supplied, complete, replacement_sp, both_accept, *, check_acceptance=True):
    if policy not in COUNTRY_TERMS.get(label, ()):
        raise ValueError("Choose a printed surrender provision for the selected nation.")
    definitions = view.load_unit_definitions_lookup()
    sites = {view.canonical_hex_key(site) for site in sites}
    occupied_policies = ("romania_cities", "hungary_soviet", "finnish_surrender", "finnish_armistice")
    if policy == "finnish_surrender":
        if not view.soviet_attack_on_finland_recorded():
            raise ValueError("Record the Continuation War before applying Finnish surrender.")
        sites = {view.canonical_hex_key(key) for key, city in FINNISH_SOURCES.items()
                 if city in ("Helsinki", "Turku", "Tampere")}
    if policy == "finnish_armistice" and not view.turn_state["at_game_turn_start"]:
        raise ValueError("Review the mutual Finnish armistice at the start of the Game Turn.")
    if policy in occupied_policies:
        for site in sites:
            props = view.map_definitions.get(site, {})
            settlement = (props.get("settlement") or {}).get("type")
            port = (props.get("port") or {}).get("type")
            eligible = (settlement in ("Major City", "Small City") or bool(port)) if policy == "finnish_armistice" else (
                settlement in GOVERNMENT_SETTLEMENTS)
            if not terrain_component_verified(props) or view.hexes.get(site, {}).get("owner_side") != "allied" or not eligible:
                raise ValueError("Each named objective must be a reviewed Allied-held city or an eligible armistice port.")
        if policy == "romania_cities":
            references = {view.mapped_hex_reference(site).upper().rsplit(":", 1)[-1] for site in sites}
            if not {"0719", "0818", "0822"}.issubset(references):
                raise ValueError("Include both Bucharest hexes and Ploesti in the reviewed Romanian city list.")
        strength = 0
    else:
        candidates = [site for site in view.map_definitions if nationality_key(view.starting_nationality(site) or "") == label] if not sites else sites
        candidates = set(candidates)
        if any(nationality_key(view.starting_nationality(site) or "") != label for site in candidates):
            raise ValueError("The counting hexes must be in the selected nation's reviewed territory.")
        factors = defaultdict(int)
        for unit in view.units.values():
            site = unit["hex_key"]
            definition = definitions.get(unit["type_id"], {})
            if (site not in candidates or definition.get("counter_category") != "Ground unit"
                    or view.campaign_unit_side(definition) != "allied"):
                continue
            valid = WESTERN_NAMES | SOVIET_NAMES if policy == "slovakia_entry" else WESTERN_NAMES
            if unit_nation(definition) not in valid:
                continue
            if definition.get("review_status") != "Verified":
                raise ValueError("Verify the qualifying combat counters before counting the threshold.")
            face = view.effective_unit_face(unit)
            value = (view.combat_stacking_points(definition, face, unit["name"]) if policy == "hungary_western"
                     else printed_ground_strength(definition, face, attacking=True))
            if value is None:
                raise ValueError("Review the printed strength of all qualifying forces.")
            if value > 0:
                factors[site] += value
        if policy == "slovakia_entry" and factors:
            site = max(factors, key=factors.get)
            sites, strength = {site}, factors[site]
        else:
            sites, strength = set(factors), sum(factors.values())
    date = [view.turn_state[key] for key in ("year", "month", "half")]
    evidence = {"policy": policy, "sites": [list(site) for site in sorted(sites)], "supplied": supplied, "complete": complete,
                "replacement_sp": replacement_sp, "strength": str(strength), "both_accept": both_accept}
    if check_acceptance:
        national_terms(label, evidence, date)
    else:
        finnish_armistice_evidence(evidence, date)
    return date, evidence


def record_national_decision(view, nation_id, operation, *, destination=None, supplied=False, no_evasion=False,
                             no_exile=False, exile_basis="", friendly_neutral=False, remove_exiles=False,
                             confirmed=False, ruling="", naval_faces=None, fleet_unit=None, policy="", sites=(),
                             complete=False, replacement_sp="0", both_accept=False, loyal_ids=(), sponsor_id=None,
                             nearest_port=False, withdrawal_sites=()):
    if not view.board_records or view.history_blocked() or not confirmed or not ruling.strip():
        raise ValueError("Confirm the reviewed government or surrender decision.")
    nations = {row["nation_id"]: row for row in view.player_setup["nations"]
               if row.get("kind", "nation") == "nation"}
    nation = nations.get(nation_id, {})
    identity = view.campaign_identity()
    seats, outcomes = seat_status(view)
    side = identity.side(nation_id)
    if (side not in OPPONENT and nation_id in outcomes
            and operation in ("transfer", "fleet_arrival", "finnish_internment", *FINNISH_TERRITORIAL_DECISIONS)):
        side = OPPONENT[outcomes[nation_id]["payload"]["side"]]
    if side not in OPPONENT:
        raise ValueError("Choose the government of a belligerent nation.")
    names = {nationality_key(name) for name in [nation["name"], *nation.get("aliases", ())]}
    origin = tuple(seats[nation_id]) if nation_id in seats else None
    destination = view.canonical_hex_key(destination) if destination is not None else None
    window = view.movement_window()
    definitions = view.load_unit_definitions_lookup()
    nationals = {uid: unit for uid, unit in view.units.items()
                 if unit_nation(definitions.get(unit["type_id"], {})) in names and not unit.get("naval_owner")}
    active = {uid: unit for uid, unit in nationals.items()
              if unit["hex_key"] is not None or unit.get("naval_cargo")}
    changes, ownership, orders, unvisited = [], [], {}, {}
    before_groups, after_groups, fleet_result = {}, {}, None
    terms, date, sponsor = None, None, None
    cause = None
    actor = side

    def homeland(key):
        return bool(key and nationality_key(view.starting_nationality(key) or "") in names)

    territory = None
    if operation == "finnish_internment":
        source = outcomes.get(nation_id)
        original = source["payload"] if source else {}
        area = {tuple(key) for key in original.get("terms", {}).get("withdrawal_sites", ())}
        if (not area or window[0] != original["window"][0] or window[2] != "end_player_turn"
                or phasing_side(view.turn_state) != "axis"):
            raise ValueError("Review German internment at the end of the German turn that accepted the Finnish armistice.")
        cause, actor = source["action_id"], "allied"
        forces = german_armistice_forces(view, area)
        groups = NavalTaskGroups(view).states()
        for uid, unit in forces.items():
            if definitions[unit["type_id"]].get("review_status") != "Verified":
                raise ValueError(f"Verify the interned counter {unit['name']} first.")
            if gid := unit.get("naval_task_group"):
                group = groups.get(gid)
                if not group or group.get("cargo"):
                    raise ValueError("Review any convoy cargo before interning this group.")
                before_groups[gid] = group
            changes.append({"unit_id": uid, "before": unit, "after": None})
        for gid, group in before_groups.items():
            members = [uid for uid in group["members"] if uid not in forces]
            if members:
                after_groups[gid] = {**group, "members": members}
    elif operation in FINNISH_TERRITORIAL_DECISIONS:
        source = outcomes.get(nation_id)
        if (not source or nationality_key(nation["name"]) != "finland"
                or source["payload"].get("terms", {}).get("policy") != "finnish_armistice" or not complete):
            raise ValueError("Confirm the reviewed territory of the recorded mutual Finnish armistice.")
        cause, actor = source["action_id"], source["payload"]["side"]
        stamped = {tuple(site) for entry in entries(view) if entry["kind"] == NATIONAL_SURRENDER
                   and entry["payload"]["operation"] == "petsamo" and entry["payload"]["cause"] == cause
                   for site in entry["payload"]["territory"]}
        if operation == "petsamo":
            if stamped:
                raise ValueError("Record the reviewed Petsamo cession once per armistice.")
            territory = {view.canonical_hex_key(site) for site in sites}
            if not territory or any(not homeland(key) or not terrain_component_verified(view.map_definitions.get(key, {}))
                                    for key in territory):
                raise ValueError("List every reviewed Petsamo hex inside the printed hashed boundary east of Siskeli.")
            recipient = actor
        else:
            if not stamped or window[0] < source["payload"]["window"][0] + 6:
                raise ValueError("Settle neutrality after the Petsamo cession and the six-Game-Turn withdrawal period.")
            territory = {key for key in view.map_definitions if homeland(key)} - stamped
            area = {tuple(key) for key in source["payload"]["terms"].get("withdrawal_sites", ())} - stamped
            if not territory or any(unit["hex_key"] in territory | area and
                                    definitions.get(unit["type_id"], {}).get("counter_category") not in ("Marker", "Facility")
                                    and (unit["hex_key"] in territory or unit_nation(definitions.get(unit["type_id"], {})) in SOVIET_NAMES)
                                    for unit in view.units.values()):
                raise ValueError("Resolve non-marker counters still in the reviewed Finnish homeland before settling neutrality.")
            recipient = "neutral"
        for key in sorted(territory):
            record = view.hexes.get(key)
            if record is None:
                record = unvisited[key] = view.movement_hex_record(key)
            if record.get("owner_side") != recipient:
                ownership.append({"key": list(key), "before": record.get("owner_side"), "after": recipient})
    elif operation == "fleet_arrival":
        source = outcomes.get(nation_id)
        order = source["payload"]["naval_orders"].get(fleet_unit) if source else None
        unit = active.get(fleet_unit)
        if not order or not unit or unit["hex_key"] != destination:
            raise ValueError("Choose a pending surrender ship after sailing it to its destination port.")
        cause, actor = source["action_id"], source["payload"]["side"]
        fleet_result = order["result"]
        if fleet_result != "extended_to_friendly_neutral" and nearest_port is not True:
            raise ValueError("Confirm the nearest eligible port, including any applicable off-map choices.")
        required_owner = actor if fleet_result == "capture" else "neutral"
        props = view.map_definitions.get(destination, {})
        if (not (props.get("port") or {}).get("type") or not props.get("port_component_verification_source")
                or view.hexes.get(destination, {}).get("owner_side") != required_owner):
            raise ValueError(f"The surrendered ship must have arrived at a reviewed {required_owner} port.")
        if fleet_result != "extended_to_friendly_neutral":
            captured = None
            if fleet_result == "capture":
                captured = {**unit, "naval_owner": actor}
                for field in ("naval_task_group", "naval_readiness", "naval_port_work", "naval_start_location"):
                    captured.pop(field, None)
            changes.append({"unit_id": fleet_unit, "before": unit, "after": captured})
            if group_id := unit.get("naval_task_group"):
                group = NavalTaskGroups(view).states().get(group_id)
                if (not group or not group.get("port") or group.get("cargo")
                        or fleet_unit not in group["members"] or tuple(group["site"]) != destination):
                    raise ValueError("Review the arrived fleet and any cargo before resolving surrender at the port.")
                before_groups[group_id] = group
                remaining = [uid for uid in group["members"] if uid != fleet_unit]
                if remaining:
                    after_groups[group_id] = {**group, "members": remaining}
    elif operation == "transfer":
        source = outcomes.get(nation_id)
        if not source or window[0] <= source["payload"]["window"][0]:
            raise ValueError("Apply the territorial decision on or after the Game Turn following surrender.")
        if source["payload"].get("terms", {}).get("policy") == "finnish_armistice":
            raise ValueError("The Finnish armistice leaves Finland neutral. Review withdrawal and Petsamo under the separate armistice terms.")
        if source["payload"]["operation"] == "exile":
            raise ValueError("Review exile territory under 7.H.2.f after the last loyal regular ground unit leaves.")
        cause, actor = source["action_id"], source["payload"]["side"]
        occupants = defaultdict(list)
        for unit in view.units.values():
            if unit["hex_key"] is not None:
                occupants[unit["hex_key"]].append(unit)
        for key in view.map_definitions:
            if not homeland(key):
                continue
            # National loyalists retain their hex until they leave. Unclassified
            # national counters also hold the transfer for review.
            if any(unit["unit_id"] in nationals and definitions.get(unit["type_id"], {}).get("counter_category")
                   not in ("Marker", "Facility") for unit in occupants[key]):
                continue
            record = view.hexes.get(key)
            if record is None:
                record = unvisited[key] = view.movement_hex_record(key)
            if record.get("owner_side") != actor:
                ownership.append({"key": list(key), "before": record.get("owner_side"), "after": actor})
        if not ownership:
            raise ValueError("No remaining homeland hexes can transfer while loyalists still occupy them.")
    elif operation == "national_terms":
        if nation_id in outcomes or side != "axis":
            raise ValueError("These printed provisions apply once to the Axis nation.")
        date, terms = reviewed_country_terms(view, nationality_key(nation["name"]), policy, sites, supplied,
                                             complete, replacement_sp, both_accept)
        if policy == "finnish_armistice" and withdrawal_sites:
            area = {view.canonical_hex_key(key) for key in withdrawal_sites}
            if any(not terrain_component_verified(view.map_definitions.get(key, {})) for key in area):
                raise ValueError("The withdrawal area needs reviewed Finnish and Baltic hexes.")
            terms["withdrawal_sites"] = [list(key) for key in sorted(area)]
        actor = "allied"
        all_groups = NavalTaskGroups(view).states()
        for uid, unit in nationals.items():
            if definitions[unit["type_id"]].get("counter_category") not in ("Ground unit", "Air unit", "Naval unit"):
                continue
            if unit.get("naval_cargo") or unit.get("landing_barge_cargo"):
                raise ValueError("Review and unload this nation's embarked forces and landing barges before applying the national withdrawal.")
            changes.append({"unit_id": uid, "before": unit, "after": None})
            if group := unit.get("naval_task_group"):
                if group not in all_groups or all_groups[group].get("cargo"):
                    raise ValueError("Review and unload this naval group's cargo before removing the national ships.")
                before_groups[group] = all_groups[group]
        removed = {item["unit_id"] for item in changes}
        for group, before in before_groups.items():
            surviving = [uid for uid in before["members"] if uid not in removed]
            if surviving:
                after_groups[group] = {**before, "members": surviving}
    else:
        if nation_id in outcomes:
            raise ValueError("This government already has a recorded outcome.")
        if operation != "seat" and view.turn_state["at_game_turn_start"]:
            raise ValueError("Record the decision during a Player Turn.")
        if operation in ("evade", "exile", "unconditional") and phasing_side(view.turn_state) != side:
            cause = hostile_capture(view, origin, side) if origin else None
            if not cause:
                raise ValueError("The opposing Player Turn requires a recorded lost attack or overrun at the government seat.")
        if operation in ("seat", "evade"):
            props = view.map_definitions.get(destination, {})
            if (not terrain_component_verified(props) or (props.get("settlement") or {}).get("type") not in GOVERNMENT_SETTLEMENTS
                    or ((operation == "seat" or cause) and not homeland(destination))
                    or view.hexes.get(destination, {}).get("owner_side") != side):
                raise ValueError("Choose a reviewed friendly city or town in the permitted territory.")
            if operation == "evade":
                if not supplied:
                    raise ValueError("Confirm General Supply at the destination.")
                friendly = any(unit["hex_key"] == destination
                               and view.campaign_unit_side(definitions.get(unit["type_id"], {})) == side
                               and definitions.get(unit["type_id"], {}).get("review_status") == "Verified"
                               and definitions.get(unit["type_id"], {}).get("counter_category") == "Ground unit"
                               for unit in view.units.values())
                if not friendly and view.get_hex_ezoi_level(destination, side) != "None":
                    raise ValueError("The destination must have a verified friendly ground occupant or be outside enemy ZOI.")
        elif operation in SURRENDER_RESULTS:
            actor = OPPONENT[side]
            if cause and not no_evasion:
                raise ValueError("Review the available homeland evasion destinations before surrender or exile.")
            if operation == "exile":
                loyal = set(loyal_ids)
                host_sponsor = nations.get(sponsor_id, {})
                if loyal:
                    if (not remove_exiles or not loyal <= active.keys() or identity.side(sponsor_id) != side
                            or sponsor_id == nation_id or any(definitions[active[uid]["type_id"]].get("counter_category")
                                                            not in ("Ground unit", "Air unit") for uid in loyal)):
                        raise ValueError("Select only reviewed national loyalists and their allied raising and equipping nation.")
                    sponsor = {"name": host_sponsor["name"], "nation_id": sponsor_id, "units": sorted(loyal)}
                if exile_basis == "overseas":
                    if destination not in view.map_definitions or view.hexes.get(destination, {}).get("owner_side") != side:
                        raise ValueError("Choose the nation's reviewed friendly overseas possession.")
                elif exile_basis in ("allied_distance", "allied_water"):
                    host = nationality_key(view.starting_nationality(destination) or "") if destination else ""
                    hosts = [item for item in identity.nations_on(side) if item["nation_id"] != nation_id
                             and host in {nationality_key(name) for name in [item["name"], *item.get("aliases", ())]}]
                    if not hosts or view.hexes.get(destination, {}).get("owner_side") != side:
                        raise ValueError("Choose a reviewed friendly allied capital for exile.")
                    if hosts[0]["nation_id"] in seats and seats[hosts[0]["nation_id"]] != list(destination):
                        raise ValueError("Select the recorded seat of the allied host government.")
                    if exile_basis == "allied_distance":
                        nearby = view.hex_distances([destination], 14)
                        if any(unit["hex_key"] in nearby and view.campaign_unit_side(definitions.get(unit["type_id"], {})) == actor
                               and definitions.get(unit["type_id"], {}).get("counter_category") in ("Ground unit", "Naval unit", "Air unit")
                               for unit in view.units.values()):
                            raise ValueError("Enemy forces are within 14 hexes of the proposed host capital.")
                else:
                    raise ValueError("Review the overseas possession or the allied-capital exile condition.")
            if operation == "unconditional" and (not no_evasion or not no_exile):
                raise ValueError("Confirm no eligible government evasion or exile destination remains.")
            if operation == "unconditional" or (operation == "exile" and remove_exiles):
                affected = nationals if operation == "unconditional" else active
                for uid, unit in affected.items():
                    definition = definitions.get(unit["type_id"], {})
                    category = definition.get("counter_category")
                    if category in ("Ground unit", "Air unit"):
                        if sponsor and uid in sponsor["units"]:
                            if definition.get("review_status") != "Verified":
                                raise ValueError("Verify the designated exile counter before assigning a sponsor.")
                            continue
                        if unit.get("naval_cargo"):
                            raise ValueError("Resolve the embarked national forces in their convoy before surrender.")
                        if definition.get("review_status") != "Verified":
                            raise ValueError(f"Review {unit['name']} before removing national forces.")
                        changes.append({"unit_id": uid, "before": unit, "after": None})
            if operation == "unconditional":
                fleet = [uid for uid, unit in nationals.items()
                         if definitions.get(unit["type_id"], {}).get("counter_category") == "Naval unit"]
                if any(nationals[uid].get("landing_barge_cargo") for uid in fleet):
                    raise ValueError("Review the cargo carried by the nation's landing barges before resolving surrender.")
                if naval_faces is not None and len(naval_faces) != len(fleet):
                    raise ValueError("Enter one naval surrender die digit per national naval counter.")
                for index, uid in enumerate(sorted(fleet)):
                    roll = view.dice_service.roll("1D10", purpose=f"Naval surrender · {nationals[uid]['name']}",
                                                 manual_faces=None if naval_faces is None else [naval_faces[index]])
                    orders[uid] = {"roll": roll, "friendly_neutral": friendly_neutral,
                                   "result": naval_disposition(roll, friendly_neutral), "name": nationals[uid]["name"]}
        else:
            raise ValueError("Choose a government or surrender action.")
    row = {"operation": operation, "nation": nation_id, "nation_name": nation["name"], "side": actor,
           "window": window, "origin": list(origin) if origin else None, "destination": list(destination) if destination else None,
           "cause": cause, "ruling": ruling.strip(), "exile_basis": exile_basis, "counter_changes": changes,
           "ownership_changes": ownership, "naval_orders": orders}
    if operation == "fleet_arrival":
        row.update(fleet_unit=fleet_unit, fleet_result=fleet_result, nearest_port=nearest_port,
                   before_groups=before_groups, after_groups=after_groups)
    if operation == "finnish_internment":
        row.update(before_groups=before_groups, after_groups=after_groups)
    if terms:
        row.update(terms=terms, date=date, before_groups=before_groups, after_groups=after_groups)
    if sponsor:
        row["sponsor"] = sponsor
    if territory is not None:
        row["territory"] = [list(site) for site in sorted(territory)]
        row["at_game_turn_start"] = view.turn_state["at_game_turn_start"]
    pictures = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                for change in changes if change["after"] and change["after"]["hex_key"] is not None}
    append_event(view.action_history, NATIONAL_SURRENDER, row, f"{nation['name']} · {operation.replace('_', ' ')}")
    view.hexes.update(unvisited)
    view.apply_hex_ownership(ownership, "after")
    view.apply_combat_counter_snapshots(changes, "after", pictures)
    view.stack_changed.emit()
    view.history_changed.emit()
    return row
