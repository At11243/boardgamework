"""Record a traced Continental General Supply chain as a campaign action."""

from game.action_history import append_event, replacement_history, terminal_losses
from counters.counter_faces import face_pixmap, flipped_instance, identified_face
from rules.foundations import effective_option
from rules.replacements import NATIONAL_SRP_POOL
from rules.sides import nationality_key
from rules.logistics import supply_balances
from rules.national_operations import german_ground
from rules.terminal_supply import (MOTORISED_QM_TYPES, QM_EMPLACEMENT, QM_REPLACEMENT, QM_WEATHER_LOSSES, RIVER_QM_TYPE, RMY_CITIES,
                                   TERMINAL_EMPLACEMENT, TERMINAL_REPLACEMENT, motorised_qm_faces, motorised_qm_replacement_cost,
                                   motorised_qm_rating, printed_qm_capacities, quartermaster_work, river_qm_faces,
                                   river_qm_port_allowed, rmy_exit_count, terminal_faces, terminal_work)
from rules.turn_sequence import phasing_side


def resolve_german_qm_weather(view):
    """R16a 17.C.4.k.iv, printed pp147–148 / PDF pp149–150."""
    definitions = view.load_unit_definitions_lookup()
    exposed = []
    weather_by_site = {}
    for uid, unit in sorted(view.units.items()):
        definition = definitions.get(unit["type_id"], {})
        site = unit["hex_key"]
        if (site is None or unit.get("naval_cargo") or view.counter_housed(unit)
                or not german_ground(definition) or view.campaign_unit_side(definition, unit) != "axis"):
            continue
        ratings = definition.get("ground", {})
        if not any((face.get("unit_type_override") or definition.get("unit_type")) in MOTORISED_QM_TYPES
                   and str(face.get("movement")).strip() == "10" for face in ratings.values()):
            continue
        if site not in weather_by_site:
            weather_by_site[site] = (view.evaluate_hex_weather(site).get("value") or {}).get("weather")
        weather = weather_by_site[site]
        if weather not in ("G", "P", "S"):
            raise ValueError(f"Review weather at {view.mapped_hex_reference(site)} for {unit['name']}'s Quartermaster check.")
        if weather in ("P", "S"):
            exposed.append((uid, unit, weather))
    if not exposed:
        return
    checks, changes = [], []
    for uid, unit, weather in exposed:
        roll = view.dice_service.roll("1D10", purpose=f"{unit['name']}: German Quartermaster weather")
        checks.append({"unit_id": uid, "site": unit["hex_key"], "weather": weather, "roll": roll})
        if roll["value"] >= 4:
            changes.append({"unit_id": uid, "before": unit, "after": None})
    append_event(view.action_history, QM_WEATHER_LOSSES, {
        "window": view.movement_window(), "side": "axis", "checks": checks, "counter_changes": changes,
        "ruling": "R16a 17.C.4.k.iv, printed pp147–148 / PDF pp149–150.",
    }, f"Checked {len(checks)} German Quartermasters in Poor or Severe weather. Lost {len(changes)}.")
    view.apply_combat_counter_snapshots(changes, "after", {})
    if changes:
        view.stack_changed.emit()


def manage_quartermaster(view, nation, site, uid, operation):
    from game.resource_logistics import qm_freight_issue
    from game.supply_profiles import port_class, profile_at

    window = view.movement_window()
    side = phasing_side(view.turn_state)
    unit = view.units.get(uid, {})
    definition = view.load_unit_definitions_lookup().get(unit.get("type_id"), {})
    river = river_qm_faces(definition)
    faces = river or motorised_qm_faces(definition)
    if (not faces or view.history_blocked() or window[2] != "initial_administration" or site is None
            or view.supply_logistics_targets(nation, side=side).get(uid) not in MOTORISED_QM_TYPES | {RIVER_QM_TYPE}
            or view.hexes.get(site, {}).get("owner_side") != side or unit["hex_key"] != site
            or unit.get("entrained") or unit.get("naval_cargo") or view.counter_housed(unit)):
        raise ValueError("Choose a placed, reviewed motorised or river Quartermaster during friendly Initial Administration.")
    if qm_freight_issue(view, unit, "Emplacement"):
        raise ValueError("Unload the Quartermaster's consignment before changing its face.")
    face = identified_face(unit, unit.get("face_assignment") or definition, view.counter_project_dir)
    state, active = quartermaster_work(operation, unit.get(QM_EMPLACEMENT), face, faces, window)
    evidence = {}
    if river:
        evidence.update(river=True, nation=nation)
        if operation == "emplace" or operation == "complete" and active == faces["OP"]:
            port = port_class(view, site)
            profile = profile_at(view, nation, site)
            capacity = None
            if port == "General Port":
                limits = printed_qm_capacities(definition["ground"])
                if len(limits) == 1:
                    capacity = limits.pop()
            general = bool(profile and profile["payload"].get("general_rqm"))
            if not river_qm_port_allowed(port, capacity, general):
                raise ValueError("Emplace a River QM at a verified Large or Great Port, or use the reviewed 10-SP General Port exception.")
            evidence["river_port"] = {"class": port, "capacity": str(capacity) if capacity is not None else None,
                                      "profile": profile["action_id"] if port == "General Port" else None}
    updated, pixmap = (flipped_instance(unit, view.counter_project_dir) if active != face
                       else (dict(unit), face_pixmap(unit, view.counter_project_dir)))
    if state is None:
        updated.pop(QM_EMPLACEMENT)
    else:
        updated[QM_EMPLACEMENT] = state
    changes = [{"unit_id": uid, "before": unit, "after": updated}]
    message = {"emplace": "Began Quartermaster emplacement", "pack": "Began packing Quartermaster",
               "complete": "Completed Quartermaster work"}[operation]
    append_event(view.action_history, QM_EMPLACEMENT, {"window": window, "side": side, "site": site, "faces": faces,
                 "operation": operation, "from_face": face, **evidence,
                 "ruling": ("R16a 15.L.3.d, printed p123 / PDF p125." if river else "R16a 15.L.2.h, printed p122 / PDF p124."),
                 "counter_changes": changes}, f"{message} · {unit['name']}")
    view.apply_combat_counter_snapshots(changes, "after", {uid: pixmap})
    view.stack_changed.emit()
    view.history_changed.emit()
    return message


def rear_command_site(view, site):
    """R16a 15.N.1: a town or city, or three different transport hexsides."""
    from game.rail_work import RailNetwork
    from rules.supply import LOC_LINK_STAGE

    props = view.map_definitions.get(site, {})
    if ("Verified" in (props.get("review_status"), props.get("details_review_status"))
            and (props.get("settlement") or {}).get("type") in (*RMY_CITIES, "Large Town")):
        return True
    rail = RailNetwork(view)
    neighboring = {end for end, _ in view.movement_neighbors(site, {})}
    exits = {end for end, _ in rail.links.get(site, ()) if end in neighboring and rail.reviewed(site, end)}
    for row in view.transport_segments.values():
        if row["type"] not in LOC_LINK_STAGE and row["type"] != "Track":
            continue
        if site in (row["source_key"], row["target_key"]):
            end = row["target_key"] if row["source_key"] == site else row["source_key"]
            if end in neighboring and rail.reviewed(site, end):
                exits.add(end)
    return len(exits) >= 3


def record_general_distribution(graph, origin, relays, *, ruling, **inputs):
    view, uid = graph.view, graph.uid
    window = view.movement_window()
    if view.history_blocked() or window[2] != "initial_supply_and_events":
        raise ValueError("Confirm General Supply distribution in Initial Supply and Events.")
    before = view.units[uid]
    if view.ground_supply_status(before) == "Offensive":
        raise ValueError("Offensive Supply is already recorded for that counter.")
    trace = graph.trace(origin, "msr", relays, evidence=ruling, **inputs)
    if not trace.found or not trace.distribution:
        raise ValueError(trace.report)
    after = view._ground_supply_assessment(before, "General", trace=trace)
    if trace.distribution["terminal_id"]:
        after["ground_supply"]["distribution_source"] = {
            "terminal_id": trace.distribution["terminal_id"], "army_group_id": trace.distribution["army_group_id"]}
    if before == after:
        raise ValueError("This supply finding is already recorded.")
    row = {"operation": "hq_general", "nation": graph.nation, "side": graph.side, "hex_key": list(origin),
           "player_turn": window[:2], **trace.distribution, "route": trace.report,
           "counter_changes": [{"unit_id": uid, "before": before, "after": after}]}
    history = view.action_history
    supply_balances([*history["entries"][:history["cursor"]], {"kind": "supply_logistics", "payload": row}])
    append_event(history, "supply_logistics", row, f"{before['name']} · General Supply distributed through the Continental chain")
    view.units[uid] = after
    view.stack_changed.emit()
    view.history_changed.emit()
    return trace


def gsp_hq_allocation(view, nation, stockpile, uid, army_id, corps_id, *, offensive, rail_gauge=None):
    """Use the stock co-located with an Army HQ (15.B.3, 15.C.2.b, 15.O.2.i)."""
    from game.supply_graph import SupplyGraph
    from game.supply_profiles import profile_at

    graph = SupplyGraph(view, uid)
    army = graph.element(army_id)
    command = army and (army[0] == "army" or army[0] == "army_group" and rear_command_site(view, stockpile))
    if not command or army[1] != stockpile or graph.nation != nation:
        raise ValueError("Choose a verified Army HQ of the recipient's nation stacked with the GSP stockpile.")
    before = view.units[uid]
    current = view.ground_supply_status(before)
    if offensive and current != "General" or not offensive and current in ("General", "Offensive"):
        raise ValueError("Offensive GSP distribution requires General Supply. General spending requires an unsupplied counter.")
    definition = graph.definitions[before["type_id"]]
    points = view.combat_stacking_points(definition, view.effective_unit_face(before), before["name"])
    if points <= 0:
        raise ValueError("GSP distribution requires positive stacking points.")
    origin, notes = stockpile, []
    if corps_id:
        corps = graph.element(corps_id)
        if not corps or corps[0] != "corps":
            raise ValueError("Choose a verified Corps HQ eligible for this route.")
        if graph.engineer_corps(corps_id) and (offensive or not graph.engineer_recipient()):
            raise ValueError("An Engineer Corps HQ can only distribute General Supply to engineering units (15.P.3).")
        leg = view.trace_counter_supply(corps_id, origin, hq_nation=nation, rail_gauge=rail_gauge, profile_leg=True)
        if not leg.found:
            raise ValueError(leg.report)
        notes.append(leg.report)
        origin = corps[1]
    direct = not corps_id and graph.view.units[uid]["hex_key"] == stockpile
    if offensive and not (direct or corps_id and graph.offensive_recipient((army_id, corps_id))):
        raise ValueError("Offensive Supply requires the Army HQ's own stack or an eligible Corps HQ stack.")
    profile = profile_at(view, nation, stockpile)
    adjacent = bool(corps_id and (offensive or profile and profile["payload"]["system"] != "continental"))
    trace = view.trace_counter_supply(uid, origin, hq_nation=None if adjacent else nation,
                                      adjacent_only=adjacent, rail_gauge=rail_gauge, profile_leg=True)
    if not trace.found:
        raise ValueError(trace.report)
    notes.append(trace.report)
    after = view._ground_supply_assessment(before, "Offensive" if offensive else "General",
                                           trace=trace, preferred_hq=corps_id or army_id)
    return before, after, "\n\n".join(notes), points


def terminal_site_evidence(view, nation, site, *, uid=None, national_source=None, gauge=None, evidence="",
                           qm_feeder=None, rsr_source=None):
    from game.supply_graph import SupplyGraph
    from game.national_supply import reviewed_supply_rail_use
    from game.rail_work import RailNetwork
    from game.supply_profiles import (SupplyProfileLedger, active_profile, committed_supply_rail_network,
                                      emplaced_terminal, entries, port_class, profile_at)

    profile = profile_at(view, nation, site)
    if not profile or profile["payload"]["system"] == "continental":
        finding = view.verify_continental_terminal(nation, site, national_source, rail_gauge=gauge,
                                                   terminal_id=uid, for_emplacement=True, site_only=uid is None)
        if not finding.site_eligible or not finding.rail_path:
            raise ValueError(finding.report)
        return finding.report + ("\n" + evidence.strip() if evidence.strip() else ""), {}
    policy = active_profile(view, nation, site)["payload"]
    if port_class(view, site) in ("Large Port", "Great Port"):
        return evidence.strip() or "Reviewed Large or Great Port (15.K.1.g.ii.1).", {}
    rail, side = RailNetwork(view), phasing_side(view.turn_state)

    def links(start):
        return (end for end, kind in rail.links.get(start, ())
                if view.hexes.get(end, {}).get("owner_side") == side
                and (use := reviewed_supply_rail_use(rail, start, end, kind)) is not None and not use.supply)

    def yard(key):
        props = view.map_definitions.get(key, {})
        return ("Verified" in (props.get("review_status"), props.get("details_review_status"))
                and (props.get("settlement") or {}).get("type") in RMY_CITIES)

    local = policy["exception"] in ("libya", "egypt") and any(links(site))
    yard_site = yard(site) and rmy_exit_count(site, links, yard) >= 2
    if not (local or yard_site):
        raise ValueError("Review an eligible Overseas port or rail site and cite its connecting supply route (15.K.1.g.ii).")
    if qm_feeder is not None and rsr_source is not None:
        raise ValueError("Choose the Quartermaster route or the committed railway source for this site.")
    if rsr_source is not None:
        if not yard_site or rsr_source == site or not emplaced_terminal(view, nation, rsr_source):
            raise ValueError("Connect this reviewed yard to another operating terminal on a committed railway.")
        source_profile = active_profile(view, nation, rsr_source)
        source_policy = source_profile["payload"]
        if (source_policy["system"] not in ("exception", "no_qm") or source_policy["system"] == "no_qm"
                and port_class(view, rsr_source) not in ("Large Port", "Great Port")):
            raise ValueError("Choose a terminal with an authorized Overseas railway supply profile.")
        ledger = SupplyProfileLedger(entries(view))
        turn = view.turn_state["game_turn"]
        gauges = {row["gauge"] for (game_turn, _), row in ledger.rail.items()
                  if game_turn == turn and row["profile_id"] == source_profile["action_id"]
                  and (gauge is None or row["gauge"] == gauge)}
        if not gauges:
            raise ValueError("Commit the source railway exclusively to supply this Game Turn.")
        stage = {"east_prussia": 0, "aoi": 1, "india": 1}.get(source_policy["exception"])
        failure = "No verified rail supply route reaches this yard."
        for candidate in sorted(gauges):
            trace = view.trace_counter_supply(None, rsr_source, route_kind="rsr", allowance=40,
                                              rail_gauge=candidate, site_nation=nation, target_override=site,
                                              rail_stage=stage, profile_leg=True)
            if trace.found:
                try:
                    network = committed_supply_rail_network(view, source_profile, trace.path, ledger, rail_gauge=candidate)
                except ValueError as error:
                    failure = str(error)
                    continue
                return f"RSR on {network} (15.K.1.g.ii.2).\n{trace.report}", {"rsr_source": list(rsr_source)}
            failure = trace.report
        raise ValueError(failure)
    if qm_feeder is not None:
        if policy["system"] == "no_qm":
            raise ValueError("The optional no-QM system cannot use a Quartermaster route for emplacement.")
        graph = SupplyGraph(view, None, site_nation=nation)
        feeder = graph.element(qm_feeder)
        if not feeder or feeder[0] not in ("qm", "rqm") or not graph.operational(feeder):
            raise ValueError("Choose a verified operating Quartermaster for the emplacement route.")
        if not yard_site and (feeder[0] != "qm" or not graph.terminal(feeder[1])):
            raise ValueError("For this direct Egypt or Libya route, select a motorised Quartermaster at another operating terminal.")
        if feeder[0] == "rqm":
            river = graph.river_supply_link(feeder[1], site, feeder, policy, evidence)
            return (f"RvSR from {view.units[qm_feeder]['name']} · {len(river)} navigable hexsides "
                    "(15.K.1.g.ii.2 and 15.L.3).", {"qm_feeder": qm_feeder})
        trace = view.trace_counter_supply(None, feeder[1], route_kind="qmsr",
                                          allowance=graph.printed_movement(feeder[3]), site_nation=nation,
                                          target_override=site, profile_leg=True)
        if not trace.found:
            raise ValueError(trace.report)
        return f"QMSR from {view.units[qm_feeder]['name']} (15.K.1.g.ii).\n{trace.report}", {"qm_feeder": qm_feeder}
    if not evidence.strip():
        raise ValueError("Review the supply route serving the emplacement site (15.K.1.g.ii).")
    return evidence.strip(), {}


def lost_logistics_counters(view, nation, *, quartermaster=False):
    history = view.action_history
    definitions = view.load_unit_definitions_lookup()
    side = phasing_side(view.turn_state)
    candidates = {}
    faces = motorised_qm_faces if quartermaster else terminal_faces
    for uid, (entry, unit) in terminal_losses(history["entries"][:history["cursor"]]).items():
        definition = definitions.get(unit["type_id"], {})
        if (uid not in view.units and len(faces(definition)) == 2
                and nationality_key(definition.get("nationality") or "") == nation
                and view.campaign_unit_side(definition, unit) == side):
            if quartermaster:
                try:
                    motorised_qm_replacement_cost(motorised_qm_rating(definition["ground"]))
                except ValueError:
                    continue
            candidates[uid] = entry, unit, definition
    return candidates


def lost_supply_terminals(view, nation):
    return lost_logistics_counters(view, nation)


def terminal_replacement_pools(view, nation, definition=None, *, cost=1):
    history = view.action_history
    side = phasing_side(view.turn_state)
    service = nationality_key((definition or {}).get("service") or "")
    return {scope: values["armour"] for scope, values in replacement_history(history["entries"][:history["cursor"]])[0].items()
            if scope[:2] == (side, nation) and scope[3] != NATIONAL_SRP_POOL
            and (not service or service == "unknown" or scope[2] == service) and values["armour"] >= cost}


def prepare_logistics_replacement(view, site, before, definition, face):
    from rules.terminal_supply import TERMINAL_QM_CARRIAGE, TERMINAL_QM_RIVER

    after = dict(before)
    for key in ("entrained", "rail_travel", "ground_movement", "ground_supply", "supply_marker", "collapse_check",
                "terminal_transit", "terminal_emplacement", TERMINAL_QM_CARRIAGE, TERMINAL_QM_RIVER, "naval_cargo",
                "off_map_location", "overrun_effects", "pending_advance", QM_EMPLACEMENT):
        after.pop(key, None)
    order = max((unit["stack_order"] for unit in view.units.values() if unit["hex_key"] == site), default=-1) + 1
    after.update(hex_key=site, stack_order=order)
    after["active_face"] = identified_face(after, after.get("face_assignment") or definition, view.counter_project_dir)
    return (flipped_instance(after, view.counter_project_dir) if face != after["active_face"]
            else (after, face_pixmap(after, view.counter_project_dir)))


def replace_motorised_quartermaster(view, nation, site, uid, scope):
    """Replace a lost motorised QM at its printed capacity-class cost (R16a 15.L.2.b)."""
    from game.air_transfer import AirMission
    from maps.mapping_fields import terrain_component_verified

    window, side = view.movement_window(), phasing_side(view.turn_state)
    loss = lost_logistics_counters(view, nation, quartermaster=True).get(uid)
    props = view.map_definitions.get(site, {})
    if (view.history_blocked() or window[2] != "initial_administration" or not loss or site is None
            or not AirMission(view).friendly_owned(site, side) or not terrain_component_verified(props)
            or props.get("surface") not in ("Land", "Mixed land/water")):
        raise ValueError("Choose a recorded lost motorised Quartermaster and verified friendly land in Initial Administration.")
    definitions = view.load_unit_definitions_lookup()
    if any(unit["hex_key"] == site and view.campaign_unit_side(definitions.get(unit["type_id"], {}), unit)
           in ("axis", "allied") and view.campaign_unit_side(definitions.get(unit["type_id"], {}), unit) != side
           for unit in view.units.values()):
        raise ValueError("An enemy counter occupies the selected Quartermaster replacement hex.")
    entry, before, definition = loss
    rating = motorised_qm_rating(definition["ground"])
    cost = motorised_qm_replacement_cost(rating)
    if scope not in terminal_replacement_pools(view, nation, definition, cost=cost):
        raise ValueError(f"Choose an eligible theatre pool with {cost} Armour SRPs for this Quartermaster.")
    faces = motorised_qm_faces(definition)
    after, pixmap = prepare_logistics_replacement(view, site, before, definition, faces["movement"])
    changes = [{"unit_id": uid, "before": None, "after": after}]
    label = f"Replaced motorised Quartermaster · {before['name']}"
    append_event(view.action_history, QM_REPLACEMENT,
                 {"window": window, "side": side, "nation": nation, "service": scope[2], "theatre": scope[3],
                  "site": list(site), "faces": faces, "loss_id": entry["action_id"], "counter_changes": changes,
                  "rating": rating, "ruling": "R16a 15.L.1.a and 15.L.2.b (printed pp121–122 / PDF pp123–124)."}, label)
    view.apply_combat_counter_snapshots(changes, "after", {uid: pixmap})
    view.stack_changed.emit()
    view.history_changed.emit()
    return label


def replace_supply_terminal(view, nation, site, uid, scope, *, national_source=None, gauge=None, evidence="",
                            qm_feeder=None, rsr_source=None):
    """Pay the fixed cost for a lost terminal in Initial Administration (R16a 15.K.1.e)."""
    from game.air_transfer import AirMission

    window, side = view.movement_window(), phasing_side(view.turn_state)
    loss = lost_supply_terminals(view, nation).get(uid)
    if (view.history_blocked() or window[2] != "initial_administration" or not loss or site is None
            or not AirMission(view).friendly_owned(site, side)):
        raise ValueError("Choose a recorded lost Supply Terminal and a friendly replacement city in Initial Administration.")
    entry, before, definition = loss
    if scope not in terminal_replacement_pools(view, nation, definition):
        raise ValueError("Choose an eligible theatre pool with one Armour SRP for this Supply Terminal.")
    props = view.map_definitions.get(site, {})
    if ("Verified" not in (props.get("review_status"), props.get("details_review_status"))
            or (props.get("settlement") or {}).get("type") not in RMY_CITIES):
        raise ValueError("Replace the Supply Terminal in a verified city that qualifies for emplacement.")
    if view.supply_stock(nation, site)[0] < 3:
        raise ValueError("The replacement city needs one LP in available stock.")
    proof, route = terminal_site_evidence(view, nation, site, national_source=national_source, gauge=gauge,
                                          evidence=evidence, qm_feeder=qm_feeder, rsr_source=rsr_source)
    faces = terminal_faces(definition)
    after, pixmap = prepare_logistics_replacement(view, site, before, definition, faces["ST"])
    changes = [{"unit_id": uid, "before": None, "after": after}]
    label = f"Replaced supply terminal · {before['name']}"
    append_event(view.action_history, TERMINAL_REPLACEMENT,
                 {"window": window, "side": side, "nation": nation, "service": scope[2], "theatre": scope[3],
                  "site": list(site), "faces": faces, "loss_id": entry["action_id"], "counter_changes": changes,
                  **route,
                  "ruling": proof}, label)
    view.apply_combat_counter_snapshots(changes, "after", {uid: pixmap})
    view.stack_changed.emit()
    view.history_changed.emit()
    return label


def manage_terminal(view, nation, site, uid, operation, *, national_source=None, gauge=None, evidence="",
                    qm_feeder=None, rsr_source=None):
    """Prepare, emplace or pack the physical ST counter (15.K.1.g)."""
    from game.air_transfer import AirMission
    from rules.terminal_supply import TERMINAL_QM_CARRIAGE

    window, side = view.movement_window(), phasing_side(view.turn_state)
    unit = view.units.get(uid, {})
    definition = view.load_unit_definitions_lookup().get(unit.get("type_id"), {})
    faces = terminal_faces(definition)
    if (view.history_blocked() or window[2] != "initial_administration" or set(faces) != {"ST", "OP"}
            or unit.get("hex_key") != site or site is None or unit.get("entrained") or unit.get("terminal_transit")
            or unit.get(TERMINAL_QM_CARRIAGE)
            or view.supply_logistics_targets(nation).get(uid) != "Supply Terminal"
            or not AirMission(view).friendly_owned(site, side)):
        raise ValueError("Choose the verified friendly two-face Supply Terminal in Initial Administration.")
    route = {}
    if operation != "pack":
        if operation == "complete" and qm_feeder is None and rsr_source is None:
            history = view.action_history
            for entry in reversed(history["entries"][:history["cursor"]]):
                if entry["kind"] != TERMINAL_EMPLACEMENT:
                    continue
                row = entry["payload"]
                if row["counter_changes"][0]["unit_id"] == uid:
                    if row["operation"] == "start":
                        qm_feeder = row.get("qm_feeder")
                        rsr_source = tuple(row["rsr_source"]) if "rsr_source" in row else None
                    break
        evidence, route = terminal_site_evidence(view, nation, site, uid=uid, national_source=national_source,
                                                 gauge=gauge, evidence=evidence, qm_feeder=qm_feeder, rsr_source=rsr_source)
    face = view.effective_unit_face(unit)
    state, next_face = terminal_work(operation, unit.get("terminal_emplacement"), face, faces, window)
    updated, pixmap = (flipped_instance(unit, view.counter_project_dir) if next_face != face
                       else (dict(unit), face_pixmap(unit, view.counter_project_dir)))
    if state:
        updated["terminal_emplacement"] = state
    else:
        updated.pop("terminal_emplacement", None)
    changes = [{"unit_id": uid, "before": unit, "after": updated}]
    label = {"start": "Began terminal emplacement", "complete": "Emplaced supply terminal", "pack": "Packed supply terminal"}[operation]
    append_event(view.action_history, TERMINAL_EMPLACEMENT, {"window": window, "operation": operation,
                 "side": side, "site": list(site), "faces": faces, "from_face": face, "counter_changes": changes,
                 **route,
                 "ruling": evidence.strip() or "Released the terminal for transport."}, f"{label} · {unit['name']}")
    view.apply_combat_counter_snapshots(changes, "after", {uid: pixmap})
    view.stack_changed.emit()
    view.history_changed.emit()
    return label
