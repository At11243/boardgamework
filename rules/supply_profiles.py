"""Campaign supply systems and use records under R16a 15.C–F."""

from rules.foundations import to_fraction
from rules.air_transport import AIR_QM_RANGE_BANDS
from rules.distribution import ProfiledQuartermasterLift


SUPPLY_PROFILE = "supply_system_profile"
SUPPLY_FUND = "supply_system_funding"
SUPPLY_RAIL = "supply_system_rail"
SUPPLY_USE = "supply_system_use"
SUPPLY_AQM = "supply_system_air_qm_priority"


def air_qm_transport_efficiency(nation, year, weather):
    """German Transport Efficiency Chart, C16 printed/PDF p25 and R16a 15.L.4.c."""
    if nation != "germany" or year not in range(1939, 1944):
        return 1
    if weather in ("G", "P"):
        return to_fraction("3/2")
    if weather == "S":
        return to_fraction("1/4" if year <= 1941 else "1/2")
    raise ValueError("Resolve the German Air Quartermaster base weather for the Transport Efficiency Chart (C16 p25).")


def validate_air_service_qm_leg(row):
    reach, distance = to_fraction(row.get("range")), row.get("distance")
    if reach <= 0 or type(distance) is not int or not 0 <= distance <= reach:
        raise ValueError("Record the Air Quartermaster's reviewed range and in-range airbase.")
    return {"range": str(reach), "distance": distance}


def validate_profiled_air_qm_leg(row, site_key):
    interdiction = to_fraction(row.get("interdiction", 0))
    if interdiction < 0:
        raise ValueError("Air Quartermaster interdiction cannot increase delivery capacity.")
    extra = {"interdiction": str(interdiction)} if interdiction else {}
    if "endpoints" in row:
        ends = row["endpoints"]
        if not isinstance(ends, list) or len(ends) != 2:
            raise ValueError("Record both air-leg endpoints for Air Quartermaster interception.")
        extra["endpoints"] = [list(site_key(site)) for site in ends]
        if (extra["endpoints"][0] == extra["endpoints"][1]) != (row.get("distance") == 0):
            raise ValueError("An Air Quartermaster flight needs distinct endpoints when it travels.")
    if "feeder" in row:
        if not isinstance(row["feeder"], str) or not row["feeder"] or "endpoints" not in extra:
            raise ValueError("Identify the reserved upstream Quartermaster feeding this air leg.")
        extra["feeder"] = row["feeder"]
    if "band" not in row:
        return {**validate_air_service_qm_leg(row), **extra}
    band = row["band"]
    reach, distance = to_fraction(row.get("range")), row.get("distance")
    if (band not in ("Extended", "Long") or reach <= 0 or type(distance) is not int
            or not reach < distance <= reach * AIR_QM_RANGE_BANDS[band][0]):
        raise ValueError("The Air Quartermaster flight must fit its recorded range band.")
    return {"range": str(reach), "distance": distance, "band": band, **extra}


def mixed_service_carriers(leg):
    if handoff := leg.get("handoff"):
        return handoff["feeders"]
    carrier = leg["carrier"]
    return leg.get("carrier_pool", (carrier,)) if carrier else ()


def validate_mixed_service_qm_route(row, origin, destination, site_key):
    legs, hq = row.get("mixed_qm_legs"), row.get("qm_hq")
    if (not isinstance(legs, list) or len(legs) < 2 or not isinstance(hq, str) or not hq
            or {"qmsr_path", "rvsr_edges", "asr_path", "qm_chain", "rail_path"} & row.keys()):
        raise ValueError("Record a distinct mixed Quartermaster chain and receiving HQ.")
    normalized, carriers = [], set()
    start = list(origin)
    for leg in legs:
        if not isinstance(leg, dict):
            raise ValueError("Each supply leg needs its carrier and route.")
        kind, carrier = leg.get("kind"), leg.get("carrier")
        if (kind not in ("qmsr", "rvsr", "asr", "rsr") or list(site_key(leg.get("source"))) != start
                or kind != "rsr" and (not isinstance(carrier, str) or not carrier or carrier in carriers or carrier == hq)
                or kind == "rsr" and carrier is not None):
            raise ValueError("Each leg starts at the previous endpoint and uses a distinct Quartermaster.")
        capacity = leg.get("sp")
        if "sp" not in leg or capacity is not None and to_fraction(capacity) <= 0:
            raise ValueError("Record each leg's positive SP capacity or reviewed unlimited rating.")
        end = list(site_key(leg.get("site")))
        if end == start:
            raise ValueError("Choose a different destination for each supply leg.")
        if kind in ("qmsr", "rsr"):
            path = leg.get("path")
            if not isinstance(path, list) or len(path) < 2:
                raise ValueError("Record the connected railway or motorised Quartermaster route.")
            path = [list(site_key(key)) for key in path]
            if [path[0], path[-1]] != [start, end]:
                raise ValueError("The motorised supply route must connect both recorded endpoints.")
            evidence = {"path": path}
            if kind == "rsr":
                from rules.rail import GAUGES
                from rules.rail_capacity import valid_network

                if capacity is not None or not valid_network(leg.get("network")) or leg.get("gauge") not in GAUGES:
                    raise ValueError("A regional railway leg needs its committed network and gauge.")
                evidence.update(network=leg["network"], gauge=leg["gauge"])
                if "handoff" in leg:
                    handoff = leg["handoff"]
                    if (not isinstance(handoff, dict) or not isinstance(feeders := handoff.get("feeders"), list)
                            or not feeders or any(not isinstance(uid, str) or not uid or uid == hq or uid in carriers
                                                  for uid in feeders)
                            or len(set(feeders)) != len(feeders) or to_fraction(handoff.get("sp")) <= 0):
                        raise ValueError("Record each distinct Quartermaster and the priority lift handed to the railway.")
                    evidence["handoff"] = {"feeders": feeders, "sp": str(to_fraction(handoff["sp"]))}
                    carriers.update(feeders)
        elif kind == "rvsr":
            edges = leg.get("edges")
            water, split = leg.get("water_link"), leg.get("river_split")
            if (not isinstance(edges, list) or len(edges) > 120
                    or any(not isinstance(edge, list) or len(edge) != 2 for edge in edges)):
                raise ValueError("Record the River Quartermaster's navigable river hexsides.")
            edges = [[list(site_key(key)) for key in edge] for edge in edges]
            evidence = {"edges": edges}
            segments = [(start, end, edges)]
            if "water_link" in leg or "river_split" in leg:
                if (not isinstance(water, list) or not 1 <= len(water) <= 7
                        or type(split) is not int or not 0 <= split <= len(edges)):
                    raise ValueError("Record a valid split around the reviewed non-river stretch.")
                water = [list(site_key(key)) for key in water]
                if len(set(map(tuple, water))) != len(water):
                    raise ValueError("Use distinct hexes in the reviewed non-river stretch.")
                segments = [(start, water[0], edges[:split]), (water[-1], end, edges[split:])]
                evidence.update(water_link=water, river_split=split)
            for first, last, segment in segments:
                if ((not segment and first != last) or (segment and (first not in segment[0] or last not in segment[-1]))
                        or any(a == b for a, b in segment)
                        or any(not any(bank in b for bank in a) for a, b in zip(segment, segment[1:]))):
                    raise ValueError("The navigable river must connect the recorded endpoints and non-river stretch.")
        else:
            evidence = validate_air_service_qm_leg(leg)
            upstream = [to_fraction(sp) for item in normalized
                        if (sp := item.get("handoff", item)["sp"]) is not None]
            if upstream and (capacity is None or to_fraction(capacity) > min(upstream)):
                raise ValueError("The Air Quartermaster's capacity must fit the upstream Quartermaster limits.")
        if "carrier_pool" in leg:
            pool = leg["carrier_pool"]
            if (kind != "qmsr" or not isinstance(pool, list) or len(pool) < 2 or pool[-1] != carrier
                    or any(not isinstance(uid, str) or not uid or uid == hq or uid in carriers for uid in pool)
                    or len(set(pool)) != len(pool)):
                raise ValueError("Record distinct motorised Quartermasters for the pooled service leg.")
            evidence["carrier_pool"] = pool
            carriers.update(pool)
        normalized.append({"kind": kind, "carrier": carrier, "source": start, "site": end, "sp": capacity, **evidence})
        if carrier:
            carriers.add(carrier)
        start = end
    first = next((group[-1] for leg in normalized if (group := mixed_service_carriers(leg))), None)
    kinds = {leg["kind"] for leg in normalized}
    if (start != list(destination) or len(kinds) < 2 or row.get("qm_id") != first
            or "asr" not in kinds and any("handoff" in leg for leg in normalized)):
        raise ValueError("The mixed Quartermaster chain must begin at the terminal and reach the receiving HQ.")
    return normalized


SYSTEMS = {"continental": "Continental", "qm": "Overseas with quartermasters",
           "no_qm": "Overseas without quartermasters", "exception": "Regional rail exception"}

EXCEPTIONS = {
    "east_prussia": ("East Prussia", "15.F.1", "Germany", ()),
    "norway": ("Norway", "15.F.2", "Germany", ("Oslo",)),
    "libya": ("Libya", "15.F.3", None, ("Tripoli", "Benghazi")),
    "aoi": ("Italian East Africa", "15.F.4.a", "Italy", ("Massawa", "Addis Ababa")),
    "north_africa": ("French North Africa", "15.F.4.b", None, ()),
    "egypt": ("Egypt, Sudan and Palestine", "15.F.4.c", "United Kingdom", ()),
    "east_africa": ("Kenya and Uganda", "15.F.4.d", "United Kingdom", ()),
    "burma": ("Burma", "15.F.4.e", None, ("Rangoon", "Mandalay")),
    "malaya": ("Malaya", "15.F.4.f", None, ("Kuala Lumpur", "Singapore")),
    "sumatra": ("Sumatra", "15.F.4.g", None, ()),
    "java": ("Java", "15.F.4.g", None, ()),
    "thailand": ("Thailand", "15.F.4.h", None, ("Bangkok", "Chiang Mai")),
    "vietnam": ("Vietnam", "15.F.4.i", None, ()),
    "cambodia": ("Cambodia", "15.F.4.i", None, ("Phnom Penh", "Sihanoukville")),
    "ceylon": ("Ceylon", "15.F.4.j", None, ("Trincomalee", "Colombo")),
    "india": ("Calcutta and Dhaka to Assam", "15.F.4.k", None, ()),
}

MODES = {
    "continental": ("msr", "qmsr", "asr"),
    "qm": ("qmsr", "rvsr", "asr", "mixed"),
    "no_qm": ("port_msr", "rsr_st", "rsr_gsp", "overseas_ferry"),
    "exception": ("rsr_st", "rsr_gsp", "rsr_local", "mixed"),
}


def route_allowed(profile, mode, *, optional=False):
    if mode == "los":
        return True
    return mode in MODES[profile] and (profile != "no_qm" or optional)


def air_dropped_general(unit, window):
    supply = unit.get("ground_supply", {})
    return (supply.get("player_turn") == window[:2] and supply.get("status") == "E1"
            and supply.get("profile_mode") == "asr")


def continues_air_qm_drop(row, previous, marker, assignment):
    """Identify continuing support for the printed E2 interdiction result (15.L.4.e–f)."""
    if not previous or not assignment or assignment["operation"] != "form":
        return False
    if (previous["mode"] != "asr" or previous["status"] not in ("E1", "E2")
            or tuple(previous["window"][:2]) >= tuple(row["window"][:2])
            or assignment["window"][0] >= previous["window"][0]
            or any(previous[key] != row[key] for key in ("site", "profile_id", "unit_id", "side"))):
        return False
    legs, prior_legs = row.get("air_qm_legs", {}), previous.get("air_qm_legs", {})
    if len(legs) != 1 or set(legs) != set(prior_legs):
        return False
    air_qm = next(iter(legs))
    previous_unit = previous["counter_changes"][0]["after"]
    endpoints = legs[air_qm].get("endpoints")
    prior_marker = previous_unit.get("supply_marker", {})
    return (endpoints == [list(row["site"]), list(previous_unit.get("hex_key") or ())]
            and endpoints == prior_legs[air_qm].get("endpoints")
            and assignment["site"] == row["site"]
            and all(marker.get(key) == prior_marker.get(key) for key in ("phase_side", "onset_game_turn", "initial_level")))


def validate_regional_rail_approach(rail, site_key):
    from rules.rail import GAUGES
    from rules.rail_capacity import valid_network

    if (not isinstance(rail, dict) or rail.get("gauge") not in GAUGES or not valid_network(rail.get("network"))
            or not isinstance(rail.get("path"), list) or len(rail["path"]) < 2):
        raise ValueError("Record the committed regional railway to the first Quartermaster.")
    path = [list(site_key(site)) for site in rail["path"]]
    if len(set(map(tuple, path))) != len(path):
        raise ValueError("The railway approach needs a distinct route from the supplying terminal.")
    return {**rail, "path": path}


def validate_system_event(kind, row, site_key=tuple):
    if (not isinstance(row, dict) or not isinstance(row.get("nation"), str) or not row["nation"].strip()
            or row.get("side") not in ("axis", "allied") or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()):
        raise ValueError("Record a supply nation, side and reviewed authority.")
    row = {**row, "site": list(site_key(row.get("site")))}
    if kind == SUPPLY_PROFILE:
        system = row.get("system")
        exception = row.get("exception")
        if system not in SYSTEMS or (system == "exception") != (exception in EXCEPTIONS) or (
                system != "exception" and exception is not None):
            raise ValueError("Select one supply system and its applicable regional exception.")
        objectives = row.get("objectives", [])
        if not isinstance(objectives, list) or any(type(row.get(key, False)) is not bool for key in ("general_rqm", "high_rail_connected")):
            raise ValueError("Record reviewed exception locations and operating conditions.")
        if "mainland_rail_hex" in row:
            mainland = list(site_key(row["mainland_rail_hex"]))
            if exception != "east_prussia" or mainland == row["site"]:
                raise ValueError("A separate mainland rail hex belongs to the East Prussian exception.")
            row["mainland_rail_hex"] = mainland
        return {**row, "objectives": [list(site_key(site)) for site in objectives]}
    turn = row.get("window")
    if (not isinstance(turn, list) or len(turn) != 3 or type(turn[0]) is not int or turn[0] < 1
            or type(turn[1]) is not int or turn[1] not in (0, 1)
            or turn[2] not in ("initial_supply_and_events", "initial_administration", "combat_declare_all_attacks")):
        raise ValueError("The supply decision must identify its Player Turn and supply window.")
    if not isinstance(row.get("profile_id"), str) or not row["profile_id"]:
        raise ValueError("Record the active source profile for this decision.")
    if kind == SUPPLY_FUND:
        if row.get("purpose") not in ("general", "offensive", "air", "naval") or turn[2] == "combat_declare_all_attacks":
            raise ValueError("Fund the source for the intended use during the Initial Phase.")
    elif kind == SUPPLY_RAIL:
        if (not isinstance(row.get("network"), str) or not row["network"] or turn[2] == "combat_declare_all_attacks"):
            raise ValueError("Commit the reviewed railway to supply during the Initial Phase.")
        if "network_site" in row:
            row["network_site"] = list(site_key(row["network_site"]))
    elif kind == SUPPLY_AQM:
        upstream = row.get("upstream", [])
        if (turn[2] == "combat_declare_all_attacks" or not isinstance(upstream, list)
                or not isinstance(row.get("marker"), str) or not row["marker"] or to_fraction(row.get("sp")) <= 0):
            raise ValueError("Record an Initial Phase Air Quartermaster priority allocation and its upstream route.")
        base = list(site_key(row.get("base")))
        path_start, used, normalized = row["site"], {row["marker"]}, []
        if "rail_approach" in row:
            rail = validate_regional_rail_approach(row["rail_approach"], site_key)
            if rail["path"][0] != path_start:
                raise ValueError("The railway approach must start at the supplying terminal.")
            row["rail_approach"] = rail
            path_start = rail["path"][-1]
        crossing_recorded = False
        for link in (*upstream, row):
            if (not isinstance(link, dict) or link.get("connection") not in ("local", "road", "river", "rail")
                    or not isinstance(uid := link.get("feeder"), str) or not uid or uid in used
                    or "feeder_limit" not in link or link["feeder_limit"] is not None and to_fraction(link["feeder_limit"]) <= 0
                    or not isinstance(link.get("path"), list) or not link["path"]):
                raise ValueError("Each recorded supply link needs a distinct feeder and valid capacity.")
            feeder = list(site_key(link.get("feeder_site")))
            path = [list(site_key(site)) for site in link["path"]]
            if (path[0] != path_start or path[0] != feeder
                    or (link["connection"] == "local") != (feeder == path[-1] and len(path) == 1)):
                raise ValueError("Trace connected priority lift from the supply terminal to the Air Quartermaster base.")
            used.add(uid)
            path_start = path[-1]
            checked = {"feeder": uid, "feeder_site": feeder, "connection": link["connection"],
                       "path": path, "feeder_limit": link["feeder_limit"]}
            if link["connection"] == "rail" or "rail_transfer" in link:
                rail = validate_regional_rail_approach(link.get("rail_transfer"), site_key)
                if (link["connection"] != "rail" or rail["path"] != path
                        or not isinstance(rail.get("receiver"), str) or not rail["receiver"]):
                    raise ValueError("Record the committed railway between the two priority links.")
                checked["rail_transfer"] = rail
            if "water_link" in link:
                crossing = link["water_link"]
                if crossing_recorded or link["connection"] != "river" or not isinstance(crossing, list) or not 1 <= len(crossing) <= 7:
                    raise ValueError("Record at most one reviewed non-river stretch in the priority route.")
                crossing = [list(site_key(site)) for site in crossing]
                if (len(set(map(tuple, crossing))) != len(crossing)
                        or not any(path[index:index + len(crossing)] == crossing for index in range(len(path)))):
                    raise ValueError("The non-river stretch must be part of the recorded river route.")
                checked["water_link"] = crossing
                crossing_recorded = True
            if "members" in link:
                members = link["members"]
                if (link["connection"] == "river" or not isinstance(members, list) or len(members) < 2
                        or any(not isinstance(member, dict) for member in members)
                        or members[-1].get("feeder") != uid or members[-1].get("feeder_limit") != link["feeder_limit"]):
                    raise ValueError("Record a distinct pool of motorised feeders for the priority link.")
                used.remove(uid)
                shares = []
                for member in members:
                    member_id = member.get("feeder")
                    limit = member.get("feeder_limit")
                    share = to_fraction(member.get("sp"))
                    if (not isinstance(member_id, str) or not member_id or member_id in used
                            or "feeder_limit" not in member or share < 0
                            or limit is not None and (to_fraction(limit) <= 0 or share > to_fraction(limit))):
                        raise ValueError("Each pooled feeder needs a distinct identity and a valid reserved share.")
                    used.add(member_id)
                    shares.append({"feeder": member_id, "feeder_limit": limit, "sp": str(share)})
                if sum(to_fraction(member["sp"]) for member in shares) != to_fraction(row["sp"]):
                    raise ValueError("The booked shares must add up to the priority lift on each pooled link.")
                checked["members"] = shares
            normalized.append(checked)
        if path_start != base:
            raise ValueError("The final priority feeder must reach the recorded Air Quartermaster base.")
        rail_links = ([row["rail_approach"]] if "rail_approach" in row else [])
        for index, link in enumerate(normalized):
            if transfer := link.get("rail_transfer"):
                target = normalized[index + 1] if index + 1 < len(normalized) else None
                receiver = (target["members"][0]["feeder"] if target and "members" in target else
                            target["feeder"] if target else row["marker"])
                if transfer["receiver"] != receiver:
                    raise ValueError("The railway must reach the next recorded Quartermaster.")
                rail_links.append(transfer)
        if len({(link["network"], link["gauge"]) for link in rail_links}) > 1:
            raise ValueError("Use one committed network and gauge across the priority route.")
        row = {**row, **normalized[-1], "base": base, **({"upstream": normalized[:-1]} if upstream else {})}
    elif kind == SUPPLY_USE:
        continuation = row.get("continuing_air_qm")
        if "continuing_air_qm" in row and (not isinstance(continuation, str) or not continuation
                                          or row.get("mode") != "asr" or row.get("status") != "E2"):
            raise ValueError("Link continuing E2 support to its earlier Air Quartermaster delivery.")
        if (row.get("mode") not in {mode for modes in MODES.values() for mode in modes}
                or row.get("status") not in ("General", "Offensive", "E1", "E2") or row.get("phasing_side") not in ("axis", "allied")):
            raise ValueError("Record a supported supply route and its actual finding.")
        if (row["mode"] == "overseas_ferry" and row["status"] not in ("E1", "E2")
                or row["status"] == "E2" and row["mode"] != "overseas_ferry" and not continuation
                or row["status"] == "E1" and row["mode"] not in ("asr", "overseas_ferry")):
            raise ValueError("Use the applicable overextension grade for this supply leg.")
        if to_fraction(row.get("gsp")) < 0 or to_fraction(row.get("sp")) <= 0:
            raise ValueError("Record the supplied stacking points and any GSP debit.")
        if (row["status"] == "Offensive") != (turn[2] == "combat_declare_all_attacks"):
            raise ValueError("Record General Supply in the Initial Phase and Offensive Supply at combat declaration.")
        if not isinstance(row.get("unit_id"), str) or not isinstance(row.get("route"), str) or not row["route"].strip():
            raise ValueError("Record the recipient and route evidence.")
        if not isinstance(row.get("qm_limits"), dict) or any(not isinstance(uid, str) or not uid
                or limit is not None and to_fraction(limit) <= 0 for uid, limit in row["qm_limits"].items()):
            raise ValueError("Record each quartermaster’s applicable capacity.")
        pools = row.get("qm_pools", [])
        if not isinstance(pools, list) or any(not isinstance(pool, list) or len(pool) < 2
                or any(not isinstance(qm, str) or qm not in row["qm_limits"] for qm in pool) for pool in pools):
            raise ValueError("Record only verified co-located Quartermasters in a capacity pool.")
        pooled = [qm for pool in pools for qm in pool]
        if len(set(pooled)) != len(pooled):
            raise ValueError("A Quartermaster can join only one capacity pool on a route.")
        if "air_qm_legs" in row:
            legs = row["air_qm_legs"]
            if (row["mode"] not in ("asr", "mixed") or not isinstance(legs, dict) or not legs
                    or any(uid not in row["qm_limits"] or uid in pooled or not isinstance(leg, dict)
                           for uid, leg in legs.items())):
                raise ValueError("Record the range evidence for each Air Quartermaster flight leg.")
            row = {**row, "air_qm_legs": {uid: validate_profiled_air_qm_leg(leg, site_key) for uid, leg in legs.items()}}
        if type(row.get("local_stock")) is not bool or row["local_stock"] and row["mode"] not in ("port_msr", "rvsr", "mixed"):
            raise ValueError("The local GSP source must use the applicable port, airbase or River QM route.")
        if any(row.get(role) is not None and not isinstance(row[role], str) for role in ("army_id", "corps_id")):
            raise ValueError("Record verified HQ identities for the profiled route.")
        chain = row.get("distribution")
        if chain is not None and (not isinstance(chain, dict)
                or not isinstance(chain.get("source"), str) or not chain["source"]
                or type(chain.get("terminal_moving")) is not bool
                or chain.get("army_group_id") is not None and not isinstance(chain["army_group_id"], str)):
            raise ValueError("Record a terminal or stock source and its current distribution capacity.")
    return row


class SupplyProfileLedger:
    """Resolve active profiles and keep one funding record per purpose and source."""

    def __init__(self, entries=()):
        from rules.terminal_supply import QM_EMPLACEMENT

        self.profiles, self.funding, self.rail = {}, {}, {}
        self.recipients, self.hqs = set(), {}
        self.lift = ProfiledQuartermasterLift()
        for entry in entries:
            if entry["kind"] == QM_EMPLACEMENT:
                row = entry["payload"]
                port = row.get("river_port", {})
                if port.get("class") == "General Port":
                    profile = self.profiles.get((row["nation"], tuple(row["site"])))
                    if (not profile or profile["action_id"] != port["profile"]
                            or profile["payload"]["side"] != row["side"] or not profile["payload"].get("general_rqm")):
                        raise ValueError("A General Port emplacement must use the active River Quartermaster exception.")
                continue
            if entry["kind"] not in (SUPPLY_PROFILE, SUPPLY_FUND, SUPPLY_RAIL, SUPPLY_USE, SUPPLY_AQM):
                continue
            kind, row = entry["kind"], entry["payload"]
            key = row["nation"], tuple(row["site"])
            if kind == SUPPLY_PROFILE:
                self.profiles[key] = entry
                continue
            profile = self.profiles.get(key)
            if not profile or profile["action_id"] != row["profile_id"] or profile["payload"]["side"] != row["side"]:
                raise ValueError("The supply decision does not match the active source profile.")
            system = profile["payload"]["system"]
            stamp = (*key, *row["window"][:2])
            if kind == SUPPLY_FUND:
                key_purpose = (*stamp, row["purpose"])
                if system == "continental" or key_purpose in self.funding:
                    raise ValueError("An overseas source can be funded once per purpose in its Player Turn.")
                if row["purpose"] in ("offensive", "naval") and (*stamp, "general") not in self.funding:
                    raise ValueError("Additional LP funding requires the current General Supply expenditure.")
                self.funding[key_purpose] = row["profile_id"]
            elif kind == SUPPLY_RAIL:
                rail_key = row["window"][0], row["network"]
                if system not in ("no_qm", "exception") or rail_key in self.rail:
                    raise ValueError("This network already has an exclusive supply commitment or uses an incompatible profile.")
                self.rail[rail_key] = row
            elif kind == SUPPLY_AQM:
                if system not in ("qm", "exception") or not self.paid(profile, row["window"], row["side"], "general"):
                    raise ValueError("Priority lift needs a funded General Supply source using Quartermasters.")
                rail = row.get("rail_approach") or next((link["rail_transfer"] for link in self.lift.feeder_links(row)
                                                       if "rail_transfer" in link), None)
                if rail:
                    commit = self.rail.get((row["window"][0], rail["network"]), {})
                    if system != "exception" or commit.get("profile_id") != row["profile_id"] or commit.get("gauge") != rail["gauge"]:
                        raise ValueError("Priority lift needs the same profile's committed regional railway.")
                self.lift.reserve(row)
            else:
                if not route_allowed(system, row["mode"], optional=True):
                    raise ValueError("The recorded route is outside this supply profile.")
                paid = self.paid(profile, row["window"], row["phasing_side"], "general")
                offensive = self.paid(profile, row["window"], row["phasing_side"], "offensive")
                if (row["mode"].startswith("rsr") or row.get("network")) and self.rail.get(
                        (row["window"][0], row.get("network")), {}).get("profile_id") != row["profile_id"]:
                    raise ValueError("The recorded RSR needs its exclusive network commitment.")
                amount, gsp = to_fraction(row["sp"]), to_fraction(row["gsp"])
                gsp_required = row["mode"] == "rsr_gsp" or row["local_stock"] or row["mode"] == "overseas_ferry" and not paid
                local = row["mode"] == "rsr_local" and system == "exception" and profile["payload"]["exception"] not in (
                    "norway", "egypt", "east_africa")
                if gsp and row["phasing_side"] != row["side"]:
                    raise ValueError("Only the phasing side can expend GSPs.")
                if gsp != (amount if gsp_required else 0) or (system != "continental" and not gsp_required and not local and (
                        not paid or row["status"] == "Offensive" and not offensive)):
                    raise ValueError("The route needs the applicable source funding or one GSP per stacking point.")
                recipient = (*row["window"][:2], row["unit_id"], row["status"] == "Offensive")
                if recipient in self.recipients:
                    raise ValueError("That unit already used a profiled route for this purpose in the Player Turn.")
                self.recipients.add(recipient)
                if system == "qm":
                    armies, corps = self.hqs.setdefault(stamp, (set(), set()))
                    if row.get("army_id"):
                        armies.add(row["army_id"])
                    if row.get("corps_id"):
                        corps.add(row["corps_id"])
                    if armies & corps:
                        raise ValueError("An HQ cannot serve as both Army and Corps HQ for this source in the same Player Turn.")
                    if len(armies) > 1 or len(corps) > 4:
                        raise ValueError("An overseas terminal supports one Army HQ and up to four Corps HQs.")
                stamp = row["window"][:2]
                attacking = row["status"] == "Offensive"
                limits = {qm: to_fraction(limit) if limit is not None else None for qm, limit in row["qm_limits"].items()}
                legs = row.get("air_qm_legs", {})
                allocations, short, _, dedicated = self.lift.plan(stamp, attacking, limits, row.get("qm_pools", ()), amount, legs)
                for qm, used in allocations.items():
                    if qm not in dedicated:
                        key = (tuple(stamp), qm, attacking)
                        self.lift.loads[key] = self.lift.loads.get(key, 0) + used
                    self.lift.note_use(stamp, attacking, qm, used, short, dedicated)

    def plan_qm_allocation(self, stamp, attacking, limits, pools, amount, air_qm_legs):
        allocations, short, _, _ = self.lift.plan(stamp, attacking, limits, pools, amount, air_qm_legs)
        return allocations, short

    def paid(self, profile, window, phasing, purpose):
        row = profile["payload"]
        turn, player = window[:2]
        if phasing != row["side"]:
            turn, player = (turn, 0) if player else (turn - 1, 1)
        key = row["nation"], tuple(row["site"]), turn, player, purpose
        return self.funding.get(key) == profile["action_id"]
