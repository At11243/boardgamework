"""Record a traced Continental General Supply chain as a campaign action."""

from game.action_history import append_event
from counters.counter_faces import face_pixmap, flipped_instance
from rules.foundations import effective_option
from rules.logistics import supply_balances
from rules.terminal_supply import RMY_CITIES, TERMINAL_EMPLACEMENT, rmy_exit_count, terminal_faces, terminal_work
from rules.turn_sequence import phasing_side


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


def manage_terminal(view, nation, site, uid, operation, *, national_source=None, gauge=None, evidence=""):
    """Prepare, emplace or pack the physical ST counter (15.K.1.g)."""
    from game.air_transfer import AirMission
    from game.national_supply import reviewed_supply_rail_use
    from game.rail_work import RailNetwork
    from game.supply_profiles import active_profile, port_class, profile_at

    window, side = view.movement_window(), phasing_side(view.turn_state)
    unit = view.units.get(uid, {})
    definition = view.load_unit_definitions_lookup().get(unit.get("type_id"), {})
    faces = terminal_faces(definition)
    if (view.history_blocked() or window[2] != "initial_administration" or set(faces) != {"ST", "OP"}
            or unit.get("hex_key") != site or site is None or unit.get("entrained") or unit.get("terminal_transit")
            or view.supply_logistics_targets(nation).get(uid) != "Supply Terminal"
            or not AirMission(view).friendly_owned(site, side)):
        raise ValueError("Choose the verified friendly two-face Supply Terminal in Initial Administration.")
    if operation != "pack":
        profile = profile_at(view, nation, site)
        if not profile or profile["payload"]["system"] == "continental":
            finding = view.verify_continental_terminal(nation, site, national_source, rail_gauge=gauge,
                                                       terminal_id=uid, for_emplacement=True)
            if not finding.operational or not finding.site_eligible:
                raise ValueError(finding.report)
            evidence = finding.report + ("\n" + evidence.strip() if evidence.strip() else "")
        else:
            policy = active_profile(view, nation, site)["payload"]
            if port_class(view, site) not in ("Large Port", "Great Port"):
                rail = RailNetwork(view)

                def links(start):
                    return (end for end, kind in rail.links.get(start, ())
                            if view.hexes.get(end, {}).get("owner_side") == side
                            and (use := reviewed_supply_rail_use(rail, start, end, kind)) is not None and not use.supply)

                def yard(key):
                    props = view.map_definitions.get(key, {})
                    return ("Verified" in (props.get("review_status"), props.get("details_review_status"))
                            and (props.get("settlement") or {}).get("type") in RMY_CITIES)

                local = policy["exception"] in ("libya", "egypt") and any(links(site))
                if not evidence.strip() or not (local or yard(site) and rmy_exit_count(site, links, yard) >= 2):
                    raise ValueError("Review an eligible Overseas port or rail site and cite its connecting supply route (15.K.1.g.ii).")
            evidence = evidence.strip() or "Reviewed Large or Great Port (15.K.1.g.ii.1)."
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
                 "ruling": evidence.strip() or "Released the terminal for transport."}, f"{label} · {unit['name']}")
    view.apply_combat_counter_snapshots(changes, "after", {uid: pixmap})
    view.stack_changed.emit()
    view.history_changed.emit()
    return label
