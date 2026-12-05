"""Authorize a graph trace against the campaign's saved supply system."""

from game.action_history import append_event
from game.air_transfer import AirMission
from game.national_supply import _rail_linked_cities, national_supply_gauge, reviewed_supply_rail_use
from game.rail_work import RailNetwork, RailWork
from game.water_transport import WaterRoutes
from rules.foundations import effective_option, format_fraction, to_fraction
from rules.rail_capacity import CapacityLedger
from rules.rail_marshalling import YARD_CITY_LIMITS
from rules.resources import ownership_changes
from rules.sides import nationality_key
from rules.supply import assess_supply_marker
from rules.supply_profiles import (EXCEPTIONS, MODES, SUPPLY_FUND, SUPPLY_PROFILE, SUPPLY_RAIL, SUPPLY_USE,
                                   SYSTEMS, SupplyProfileLedger, air_dropped_general, continues_air_qm_drop, route_allowed)
from rules.turn_sequence import pending_ground_attacks, phasing_side
from rules.terminal_supply import moving_terminal


INITIAL = ("initial_supply_and_events", "initial_administration")
TERMINAL_EXCEPTIONS = ("norway", "egypt", "east_africa")
ASSAM_RAIL_SOURCES = frozenset(("calcutta", "dhaka"))
ASSAM_GENERAL_ONLY = "The Calcutta/Dhaka low-capacity exception provides General Supply only (15.F.4.k)."
AXIS_SUPPLY_PARTNERS = {
    "germany": frozenset(("italy", "romania", "hungary", "slovakia", "bulgaria", "croatia")),
    "japan": frozenset(("thailand",)),
}


def logistics_nations(view, nation, side):
    """R16a 15.K.1.i and 15.L.1.e license specified friendly foreign logistics assets."""
    yield nation
    partners = AXIS_SUPPLY_PARTNERS.get(nation)
    if side == "axis" and partners:
        yield from (label for row in view.campaign_identity().nations_on(side)
                    if (label := nationality_key(row["name"])) in partners)


def entries(view):
    history = view.action_history
    return history["entries"][:history["cursor"]]


def profile_at(view, nation, site):
    for entry in reversed(entries(view)):
        if entry["kind"] == SUPPLY_PROFILE:
            row = entry["payload"]
            if row["nation"] == nation and tuple(row["site"]) == site:
                return entry
    return None


def no_qm_enabled(view):
    return effective_option(view.turn_state["rules_profile"]["options"], "no_qm_overseas_supply")


def exception_issue(view, row):
    code = row["exception"]
    region, rule, nationality, cities = EXCEPTIONS[code]
    nation, side = row["nation"], row["side"]
    if nationality and nation != nationality_key(nationality):
        return f"Only {nationality} uses this provision ({rule})."
    sites = [tuple(site) for site in row.get("objectives", ())]
    if code == "libya":
        sites = [site for site in sites if view.hexes.get(site, {}).get("owner_side") == side]
    elif any(view.hexes.get(site, {}).get("owner_side") != side for site in sites):
        return f"{region} no longer meets its reviewed ownership requirement ({rule})."
    props = [view.map_definitions.get(site, {}) for site in sites]
    if any("Verified" not in (item.get("review_status"), item.get("details_review_status")) for item in props):
        return f"Review the printed locations in {region} ({rule})."
    settlements = [item.get("settlement") or {} for item in props]
    names = {nationality_key(city.get("name") or "") for city in settlements}
    required = {nationality_key(city) for city in cities}
    if code == "libya":
        if not names & required:
            return "Confirm friendly Tripoli or Benghazi (15.F.3)."
    elif code == "burma" and nation == "japan":
        # Barbarossa has no Java/Burma transfer ledger. The published transfer is part of the source ruling.
        if row.get("java_transfer") != 3:
            return "Record the reviewed three-point transfer from the Java net (15.F.4.e)."
    elif code == "burma" and side != "allied":
        return "Only the Allies and Japan can use the Burma railway exception (15.F.4.e)."
    elif required and not required <= names:
        return f"Confirm friendly {', '.join(cities)} ({rule})."
    if code == "norway" and tuple(row["site"]) not in {site for site, city in zip(sites, settlements)
                                                       if nationality_key(city.get("name") or "") == "oslo"}:
        return "Norway's source must be the emplaced terminal at Oslo (15.F.2)."
    if code == "india":
        origin = view.map_definitions.get(tuple(row["site"]), {})
        name = nationality_key((origin.get("settlement") or {}).get("name") or "")
        if name not in ASSAM_RAIL_SOURCES or "Verified" not in (origin.get("review_status"), origin.get("details_review_status")):
            return "Choose the reviewed printed rail source at Calcutta or Dhaka (15.F.4.k)."
        if not sites or names & ASSAM_RAIL_SOURCES or tuple(row["site"]) in sites:
            return "Identify a reviewed railway endpoint in the Assam corridor (15.F.4.k)."
    cities_on_rail = {site: site for site in sites}
    if code in ("north_africa", "vietnam"):
        classes = ("Major City", "Small City") if code == "north_africa" else ("Major City",)
        cities_on_rail = {site: nationality_key(city["name"]) for site, city in zip(sites, settlements)
                          if city.get("name") and city.get("type") in classes}
        if len(set(cities_on_rail.values())) < 2:
            return f"Choose two qualifying rail-linked cities ({rule})."
    if code in ("sumatra", "java"):
        rail = RailNetwork(view)
        yards = {site for site, city in zip(sites, settlements) if city.get("type") in YARD_CITY_LIMITS
                 and any((use := reviewed_supply_rail_use(rail, site, end, kind)) is not None and not use.supply
                         for end, kind in rail.links.get(site, ()))}
        if len(yards) < 2 or set(sites) != yards:
            return f"Choose at least two reviewed, functioning rail marshalling yards ({rule})."
    if code in ("north_africa", "vietnam", "java"):
        gauge = national_supply_gauge(view, nation)
        # A scenario capacity assignment can use a gauge outside the domestic network.
        ledger = CapacityLedger(entries(view))
        gauges = {assigned for (site, assigned), (_, owner) in ledger.assignments.items()
                  if site in cities_on_rail and owner == side}
        if gauge:
            gauges.add(gauge)
        if not any(_rail_linked_cities(view, start, side, candidate,
                                      {end: peer for end, peer in cities_on_rail.items() if name != peer}, 1)
                   for candidate in gauges for start, name in cities_on_rail.items()):
            return f"Confirm an operating friendly rail connection between the required locations ({rule})."
    if code == "east_prussia":
        mainland = tuple(row.get("mainland_rail_hex", ()))
        if mainland:
            props = view.map_definitions.get(mainland, {})
            if (mainland == tuple(row["site"]) or nationality_key(view.starting_nationality(mainland) or "") != "germany"
                    or "Verified" not in (props.get("review_status"), props.get("details_review_status"))):
                return "Review a separate printed German rail hex outside East Prussia (15.F.1)."
        if row.get("high_rail_connected") or (mainland and _rail_linked_cities(
                view, tuple(row["site"]), side, "standard", {mainland: mainland}, 1, rail_stage=0)):
            return "The East Prussian exception ends when high-capacity rail reaches the rest of Germany (15.F.1)."
    return ""


def record_profile(view, nation, side, site, system, *, ruling, exception=None, objectives=(), java_transfer=None,
                   high_rail_connected=False, general_rqm=False, mainland_rail_hex=None):
    if (not view.board_records or view.history_blocked() or view.hexes.get(site, {}).get("owner_side") != side
            or view.campaign_unit_side({"nationality": nation}) != side):
        raise ValueError("Choose a friendly owned source hex and the nation it serves.")
    if system == "no_qm" and not no_qm_enabled(view):
        raise ValueError("Enable Rule 15.E in Optional Rules before assigning this profile.")
    if system not in SYSTEMS or system == "exception" and exception not in EXCEPTIONS:
        raise ValueError("Choose the supply system and its applicable regional provision.")
    row = {"side": side, "nation": nation, "site": list(site), "system": system, "exception": exception,
           "objectives": [list(key) for key in objectives], "java_transfer": java_transfer,
           "high_rail_connected": high_rail_connected, "general_rqm": general_rqm, "ruling": ruling.strip()}
    if mainland_rail_hex is not None:
        row["mainland_rail_hex"] = list(mainland_rail_hex)
    if system == "exception" and (issue := exception_issue(view, row)):
        raise ValueError(issue)
    prior = profile_at(view, nation, site)
    if prior and prior["payload"] == row:
        return prior
    if prior and any(entry["kind"] in (SUPPLY_FUND, SUPPLY_RAIL, SUPPLY_USE) and entry["payload"]["profile_id"] == prior["action_id"]
                     and entry["payload"]["window"][0] == view.turn_state["game_turn"] for entry in entries(view)):
        raise ValueError("This profile already has funding, rail commitments or recipients in the current Game Turn.")
    append_event(view.action_history, SUPPLY_PROFILE, row, f"Supply system · {SYSTEMS[system]} at {view.mapped_hex_reference(site)}")
    view.history_changed.emit()
    return profile_at(view, nation, site)


def active_profile(view, nation, site):
    profile = profile_at(view, nation, site)
    if not profile:
        raise ValueError("Assign this source a supply system before using it in play.")
    row = profile["payload"]
    if (view.hexes.get(site, {}).get("owner_side") != row["side"]
            or view.campaign_unit_side({"nationality": nation}) != row["side"]):
        raise ValueError("The profiled source needs friendly ownership and an eligible supply nation.")
    if row["system"] == "no_qm" and not no_qm_enabled(view):
        raise ValueError("The campaign is not using optional Rule 15.E.")
    if row["system"] == "exception" and (issue := exception_issue(view, row)):
        raise ValueError(issue)
    return profile


def decision_row(view, profile, ruling):
    row = profile["payload"]
    return {"nation": row["nation"], "side": row["side"], "site": row["site"], "profile_id": profile["action_id"],
            "window": view.movement_window(), "phasing_side": phasing_side(view.turn_state), "ruling": ruling.strip()}


def emplaced_terminal(view, nation, site, *, allow_moving=False):
    side = view.campaign_unit_side({"nationality": nation})
    definitions = view.load_unit_definitions_lookup()
    allowed = tuple(logistics_nations(view, nation, side))
    candidates = []
    for unit in view.units.values():
        if unit["hex_key"] != site or unit.get("terminal_transit"):
            continue
        definition = definitions.get(unit["type_id"], {})
        ratings = definition.get("ground", {}).get(view.effective_unit_face(unit), {})
        owner = nationality_key(definition.get("nationality") or "")
        if (definition.get("review_status") == "Verified" and owner in allowed
                and (ratings.get("unit_type_override") or definition.get("unit_type")) == "Supply Terminal"
                and ((ratings.get("printed_rating") or "").strip().upper() == "OP" and not unit.get("entrained")
                     or allow_moving and moving_terminal(unit, view.units, view.turn_state["game_turn"]))
                and AirMission(view).friendly_owned(site, side)):
            candidates.append((allowed.index(owner), unit["unit_id"]))
    return min(candidates)[1] if candidates else None


def port_class(view, site):
    return (view.map_definitions.get(site, {}).get("port") or {}).get("type") if WaterRoutes(view).port(site) else None


def fund(view, nation, site, purpose, ruling):
    profile = active_profile(view, nation, site)
    row = decision_row(view, profile, ruling)
    if row["window"][2] not in INITIAL or row["side"] != phasing_side(view.turn_state) or view.history_blocked():
        raise ValueError("Fund the source in the owning side’s Initial Phase.")
    if not emplaced_terminal(view, nation, site, allow_moving=True):
        raise ValueError("LP funding requires a friendly operating Supply Terminal.")
    policy = profile["payload"]
    port = port_class(view, site)
    if policy["system"] != "exception" and port not in ("Large Port", "Great Port") and not (
            policy["system"] == "qm" and policy.get("general_rqm") and port == "General Port"):
        raise ValueError("This overseas LP source needs its applicable port class.")
    if purpose in ("offensive", "naval") and not SupplyProfileLedger(entries(view)).paid(profile, row["window"], row["side"], "general"):
        raise ValueError("Fund General Supply at this source before the additional LP expenditure.")
    row["purpose"] = purpose
    append_event(view.action_history, SUPPLY_FUND, row, f"Spent ⅓ LP for overseas {purpose} supply · {view.mapped_hex_reference(site)}")
    view.history_changed.emit()


def require_profile_funding(view, nation, site, purpose, *, overseas=True):
    profile = profile_at(view, nation, site)
    if not profile:
        return
    profile = active_profile(view, nation, site)
    if (profile["payload"]["system"] != "continental") != overseas:
        raise ValueError("The selected source profile uses a different supply system.")
    if overseas and (not emplaced_terminal(view, nation, site) or not SupplyProfileLedger(entries(view)).paid(
            profile, view.movement_window(), phasing_side(view.turn_state), purpose)):
        raise ValueError(f"The profiled overseas terminal needs current {purpose} funding.")


def assam_rail_link(view, profile, rail, capacity, network, gauge):
    site, side = tuple(profile["site"]), profile["side"]
    objectives = {tuple(key): tuple(key) for key in profile["objectives"]}

    def belongs(key):
        return rail.network_at(capacity, key, gauge, side) == network

    return belongs(site) and bool(_rail_linked_cities(view, site, side, gauge, objectives, 1, rail_stage=1, allowed_site=belongs))


def reserve_rail(view, nation, site, ruling, *, gauge=None, network_site=None):
    active = active_profile(view, nation, site)
    row = decision_row(view, active, ruling)
    if row["window"][2] not in INITIAL or row["side"] != phasing_side(view.turn_state) or view.history_blocked():
        raise ValueError("Commit rail capacity in the owning side’s Initial Phase.")
    rail = RailWork(view)
    gauge = gauge or national_supply_gauge(view, nation)
    ledger = CapacityLedger(entries(view))
    network_site = network_site or site
    policy = active["payload"]
    if network_site != site and (policy["system"] != "exception" or network_site not in view.map_definitions
            or view.hexes.get(network_site, {}).get("owner_side") != row["side"]):
        raise ValueError("A separate commitment site must be a friendly location on the reviewed regional network.")
    network = rail.network_at(ledger, network_site, gauge, row["side"])
    if not network:
        raise ValueError("Review a rail capacity network at this source before committing it.")
    if policy["exception"] == "india" and not assam_rail_link(view, policy, rail, ledger, network, gauge):
        raise ValueError("Commit an open low-capacity railway between the source and the reviewed Assam endpoint (15.F.4.k).")
    if not ledger.permits(row["window"][0], row["side"], network, rail.roster_id(nation)):
        raise ValueError("Review this nation's access to the local rail network before committing it.")
    lines = RailNetwork(view)
    required_stage = {"aoi": 1, "india": 1, "east_prussia": 0}.get(policy["exception"])
    if not any((use := reviewed_supply_rail_use(lines, network_site, end, kind)) is not None and use.gauge == gauge
               and (required_stage is None or use.stage == required_stage) and not use.supply
               and rail.network_at(ledger, end, gauge, row["side"]) == network
               for end, kind in lines.links.get(network_site, ()) if view.hexes.get(end, {}).get("owner_side") == row["side"]):
        raise ValueError("This source needs a usable friendly-owned rail connection on the reviewed network.")
    row.update(network=network, gauge=gauge, network_site=list(network_site))
    append_event(view.action_history, SUPPLY_RAIL, row, f"Reserved {network} exclusively for supply")
    view.history_changed.emit()


def committed_supply_rail_network(view, profile, path, ledger, *, rail_gauge=None):
    """Confirm that every hex of the route uses the current supply commitment."""
    row = profile["payload"]
    window = view.movement_window()
    network = None
    if row["exception"] == "norway" and any(nationality_key(view.starting_nationality(key) or "") == "sweden" for key in path):
        invaded = any(change["before"] in ("neutral", "allied") and change["after"] == "axis"
                      and nationality_key(view.starting_nationality(tuple(change["key"])) or "") == "sweden"
                      for entry in entries(view) if entry["kind"] != "hex_ownership" for change in ownership_changes(entry))
        if not invaded:
            raise ValueError("Oslo rail supply extends into Axis-held Sweden after a recorded invasion (15.F.2).")
    reservations = [record for (turn, _), record in ledger.rail.items()
                    if turn == window[0] and record["profile_id"] == profile["action_id"]]
    if not reservations:
        raise ValueError("Commit the route’s rail network exclusively to supply first.")
    rail = RailWork(view)
    capacity = CapacityLedger(entries(view))
    if row["exception"] == "aoi":
        networks = {nationality_key(name): set() for name in EXCEPTIONS["aoi"][3]}
        for objective in map(tuple, row["objectives"]):
            name = nationality_key((view.map_definitions.get(objective, {}).get("settlement") or {}).get("name") or "")
            if name in networks:
                networks[name].update(
                    reservation["network"] for reservation in reservations
                    if rail.network_at(capacity, objective, reservation["gauge"], row["side"]) == reservation["network"]
                    and capacity.limit(window[0], reservation["network"], window=window))
        if not any(massawa != addis for massawa in networks["massawa"] for addis in networks["addis ababa"]):
            raise ValueError("Commit both the Massawa and Addis Ababa low-capacity networks (15.F.4.a).")
    for reservation in reservations:
        if rail_gauge is not None and reservation["gauge"] != rail_gauge:
            continue
        if capacity.limit(window[0], reservation["network"], window=window) and all(
                rail.network_at(capacity, key, reservation["gauge"], row["side"]) == reservation["network"] for key in path):
            if row["exception"] == "india" and not assam_rail_link(
                    view, row, rail, capacity, reservation["network"], reservation["gauge"]):
                continue
            network = reservation["network"]
            break
    if network is None:
        if row["exception"] == "india":
            raise ValueError("Trace the reserved low-capacity railway between the source and the Assam endpoint (15.F.4.k).")
        raise ValueError("The RSR crossed outside the reserved local rail network.")
    return network


def supply_terms(view, profile, mode, path, status, qm_limits, sp, *, local_stock=False, qm_pools=(),
                 general_purpose="general", air_qm_legs=None, rail_gauge=None):
    row = profile["payload"]
    system, nation, site = row["system"], row["nation"], tuple(row["site"])
    if not route_allowed(system, mode, optional=no_qm_enabled(view)):
        raise ValueError(f"This route is outside the {SYSTEMS[system]} profile.")
    ledger = SupplyProfileLedger(entries(view))
    window = view.movement_window()
    phasing = phasing_side(view.turn_state)
    general = ledger.paid(profile, window, phasing, general_purpose)
    offensive = ledger.paid(profile, window, phasing, "offensive")
    network = (committed_supply_rail_network(view, profile, path, ledger, rail_gauge=rail_gauge)
               if mode.startswith("rsr") or path else None)
    if mode == "overseas_ferry" and status not in ("E1", "E2"):
        raise ValueError("The optional overseas ferry carries no Offensive Supply (15.E.1.c).")
    if row["exception"] == "india" and status == "Offensive":
        raise ValueError(ASSAM_GENERAL_ONLY)
    ledger.plan_qm_allocation(window[:2], status == "Offensive", qm_limits, qm_pools, sp, air_qm_legs or {})
    if mode == "rsr_gsp" or local_stock or mode == "overseas_ferry" and not general:
        if phasing != row["side"]:
            raise ValueError("Only the phasing side can expend GSPs.")
        return sp, network
    if mode == "rsr_local" and system == "exception" and row["exception"] not in TERMINAL_EXCEPTIONS:
        if status == "Offensive":
            raise ValueError("Use local GSP spending or a funded terminal for Offensive Supply on this exceptional rail net.")
        return 0, network
    if system != "continental" and (not general or status == "Offensive" and not offensive):
        if general_purpose == "air":
            raise ValueError("Record ⅓ LP for air supply before using the Overseas railway.")
        raise ValueError("Record ⅓ LP for General Supply and an additional ⅓ LP for Offensive Supply before use.")
    return 0, network


def continuing_air_qm_review(graph, profile, qm_id, legs):
    from game.air_quartermaster import assignment_for

    view, uid = graph.view, graph.uid
    unit = view.units[uid]
    marker = unit.get("supply_marker")
    if not marker or view.ground_supply_status(unit) != "E2" or legs is None or qm_id not in legs:
        raise ValueError("Confirm continuing Air Quartermaster support for a unit carrying E2.")
    prior = next((entry for entry in reversed(entries(view)) if entry["kind"] == SUPPLY_USE
                  and entry["payload"]["unit_id"] == uid), None)
    if prior and continues_air_qm_drop({**profile["payload"], "profile_id": profile["action_id"], "unit_id": uid,
                                      "window": view.movement_window(), "air_qm_legs": legs},
                                     prior["payload"], marker, assignment_for(view, qm_id)):
        return prior["action_id"]
    raise ValueError("Confirm the original Air Quartermaster, source and flight to this unit before continuing E2 support.")


def apply_trace(graph, origin, mode, relays, *, status, ruling, **inputs):
    view, uid = graph.view, graph.uid
    window = view.movement_window()
    if view.history_blocked() or (status == "Offensive" and window[2] != "combat_declare_all_attacks") or (
            status != "Offensive" and window[2] != "initial_supply_and_events"):
        raise ValueError("Record profiled supply in the applicable Initial or Combat substep.")
    unit = view.units[uid]
    current = view.ground_supply_status(unit)
    if status == "Offensive":
        supplied = current == "General" or mode == "asr" and air_dropped_general(unit, window)
        if graph.side != phasing_side(view.turn_state) or not supplied or not any(
                uid in attack["attacker_ids"] for attack in pending_ground_attacks(view.turn_state)):
            raise ValueError("Combat Offensive Supply needs a declared phasing attacker in General Supply.")
    elif current == "Offensive":
        raise ValueError("Offensive Supply is already recorded for that counter.")
    profile = active_profile(view, graph.nation, origin)
    trace = graph.trace(origin, mode, relays, status=status, evidence=ruling, **inputs)
    if not trace.found:
        raise ValueError(trace.report)
    data = trace.profile_use
    if not data:
        raise ValueError("Record Continental General Supply through the existing supply review.")
    row = decision_row(view, profile, ruling)
    row.update(data, unit_id=uid, status=trace.status, mode=mode, route=trace.report)
    after = view._ground_supply_assessment(unit, trace.status, trace=trace,
                                           preferred_hq=data.get("corps_id") or data.get("army_id"))
    after["ground_supply"]["profile_mode"] = mode
    if (chain := data.get("distribution")) and not chain["source"].startswith("site:"):
        after["ground_supply"]["distribution_source"] = {"terminal_id": chain["source"],
                                                         "army_group_id": chain.get("army_group_id")}
    if trace.status in ("E1", "E2") and not data.get("continuing_air_qm"):
        after["supply_marker"] = assess_supply_marker(None, "Overextended", view.turn_state, legacy_status=trace.status)
    row["counter_changes"] = [{"unit_id": uid, "before": unit, "after": after}]
    append_event(view.action_history, SUPPLY_USE, row,
                 f"{unit['name']} · {trace.status} via {SYSTEMS[profile['payload']['system']]} ({format_fraction(row['gsp'])} GSP)")
    view.units[uid] = after
    view.stack_changed.emit()
    view.history_changed.emit()
    return trace
