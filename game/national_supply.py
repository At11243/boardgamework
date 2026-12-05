"""Campaign rail evidence for national source eligibility."""

from collections import deque

from game.axis_supply_data import AXIS_SOURCE_CITIES, AXIS_SOURCE_CROSSINGS, CITY_HOMELAND_OVERRIDES
from game.nation_roster import initial_roster
from game.rail_work import RailNetwork
from game.swedish_supply_data import (
    SWEDISH_NORTHERN_CROSSINGS, SWEDISH_SAVED_GAUGE_CONFLICTS, SWEDISH_SOURCES, SWEDISH_SOURCE_CROSSINGS,
    TORNIO_CROSSING,
)
from rules.national_supply import SOURCE_ROSTER, source_eligibility, validate_source_roster
from rules.rail import NATIONAL_GAUGES, rail_segment
from rules.sides import nationality_key


# R16a 17.C.3.d.ii, printed p141 / PDF p143. Sites use Map 5's native grid.
FINNISH_SOURCES = {
    ("Map 5", "FB-PG", 45, 62): "Helsinki",
    ("Map 5", "FB-PG", 43, 54): "Turku",
    ("Map 5", "FB-PG", 37, 58): "Tampere",
    ("Map 5", "FB-PG", 43, 69): "Viipuri",
}

# Original Map 5 artwork, PG:0329–0735 via Humppila and Toijala. These
# crossings were individually checked against UICFB p4. All other links
# still require ordinary transport review, including branches off this line.
_TURKU_TAMPERE = [(43, 54), (42, 55), (41, 55), (41, 56), (40, 57),
                  (40, 58), (39, 57), (38, 58), (37, 58)]
_CORRIDOR = [("Map 5", "FB-PG", *coord) for coord in _TURKU_TAMPERE]
_REVIEWED_CROSSINGS = {
    rail_segment(a, b, "Broad Gauge Low Cap RR" if index < 5 else "Broad Gauge High Cap RR"):
    "river" if index == 2 else "clear"
    for index, (a, b) in enumerate(zip(_CORRIDOR, _CORRIDOR[1:]))
}
# Helsinki–Tampere via Kerava, Hyvinkää, Hämeenlinna and Toijala, Map 5 and UICFB p4.
_HELSINKI_TAMPERE = [(45, 62), (44, 63), (43, 62), (42, 62), (42, 61), (41, 60),
                     (41, 59), (41, 58), (40, 58), (39, 57), (38, 58), (37, 58)]
HELSINKI_SOURCE_CROSSINGS = {
    rail_segment(("Map 5", "FB-PG", *a), ("Map 5", "FB-PG", *b), "Broad Gauge High Cap RR"):
    "river" if index == 3 else "clear"
    for index, (a, b) in enumerate(zip(_HELSINKI_TAMPERE, _HELSINKI_TAMPERE[1:]))
}
_REVIEWED_CROSSINGS.update(HELSINKI_SOURCE_CROSSINGS)
# Map 5: Kerava–Lahti–Kouvola–Viipuri. The printed SA weather band
# crosses the railway here. The four river labels in the terrain records
# are away from the rail crossings shown in the original artwork.
_KERAVA_VIIPURI = [(44, 63), (43, 63), (42, 63), (41, 63), (41, 64), (42, 65),
                   (42, 66), (42, 67), (42, 68), (42, 69), (43, 69)]
VIIPURI_SOURCE_CROSSINGS = {
    rail_segment(("Map 5", "FB-PG", *a), ("Map 5", "FB-PG", *b), "Broad Gauge High Cap RR"): "clear"
    for a, b in zip(_KERAVA_VIIPURI, _KERAVA_VIIPURI[1:])
}
_REVIEWED_CROSSINGS.update(VIIPURI_SOURCE_CROSSINGS)

# R16a 15.Q.1 applies to these contingents. Opening map coverage may
# exclude home cities, so only a confirmed result is enforced here.
_DEFAULT_SOURCE_NATIONS = {
    nationality_key(label): nationality_key(entry["name"])
    for entry in initial_roster()
    if entry["nation_id"] in {"germany", "ussr", "hungary", "romania", "bulgaria", "slovakia"}
    for label in (entry["nation_id"], entry["name"], *entry["aliases"])
}

# Map 8 and UICFB p4. Each separate printed city has its own reference.
_SOVIET_CITIES = {
    ("Map 8", "FB-QF", 37, 87): ("Dniprodzerzhynsk", "Major City"),
    ("Map 8", "FB-QF", 37, 88): ("Dnipropetrovsk", "Major City"),
    ("Map 8", "FB-QF", 40, 89): ("Zaporozhe", "Major City"),
}


def reviewed_soviet_city(key, settlement):
    """Use the specific city and class already checked against native artwork."""
    return _SOVIET_CITIES.get(key) == (settlement.get("name"), settlement.get("type"))


_DNIEPER_CORRIDOR = [("Map 8", "FB-QF", col, row) for col, row in
                    ((37, 87), (37, 88), (37, 89), (38, 90), (39, 89), (40, 89))]
_REVIEWED_CROSSINGS.update({
    rail_segment(a, b, "Broad Gauge High Cap RR"): "river" if index < 2 else "clear"
    for index, (a, b) in enumerate(zip(_DNIEPER_CORRIDOR, _DNIEPER_CORRIDOR[1:]))
})
_REVIEWED_CROSSINGS.update(AXIS_SOURCE_CROSSINGS)
_REVIEWED_CROSSINGS.update(SWEDISH_SOURCE_CROSSINGS)
_REVIEWED_CROSSINGS.update(SWEDISH_NORTHERN_CROSSINGS)
_REVIEWED_CROSSINGS[TORNIO_CROSSING] = "river"


def _home_nation(key, properties):
    label = nationality_key(properties.get("starting_nation") or "")
    return CITY_HOMELAND_OVERRIDES.get(key, _DEFAULT_SOURCE_NATIONS.get(label, label))


def _friendly_owner(view, key, side, *, neutral_nation=None):
    recorded = view.hexes.get(key, {}).get("owner_side")
    if recorded == side == "neutral" and neutral_nation:
        return _home_nation(key, view.map_definitions.get(key, {})) == neutral_nation
    return None if recorded is None else recorded == side


def source_rosters(view):
    history = getattr(view, "action_history", {"entries": (), "cursor": 0})
    return {entry["payload"]["nation"]: entry["payload"] for entry in history["entries"][:history["cursor"]]
            if entry["kind"] == SOURCE_ROSTER}


def source_nation(nation):
    label = nationality_key(nation or "")
    return _DEFAULT_SOURCE_NATIONS.get(label, {"finnish": "finland", "swedish": "sweden"}.get(label, label))


def source_candidates(view, nation):
    nation = source_nation(nation)
    if row := source_rosters(view).get(nation):
        return {tuple(city["site"]): city["name"] for city in row["cities"]
                if row["required_peers"] is None or city["designated"]}
    if nation == "finland":
        return FINNISH_SOURCES
    if nation == "sweden":
        return SWEDISH_SOURCES
    return {key: name.title() for key, (name, _) in _home_city_sites(view, nation).items()}


def record_source_roster(view, nation, cities, *, gauge, complete, citation, required_peers=None):
    from game.action_history import append_event, field_site
    from maps.hex_model import is_playable_hex

    if not view.board_records or view.history_blocked():
        raise ValueError("Load the campaign and finish the active map operation before recording source evidence.")
    nation = source_nation(nation)
    roster = {source_nation(item["name"]) for item in view.player_setup["nations"] if item.get("kind") != "control_group"}
    if nation not in roster:
        raise ValueError("Select a nation in the campaign roster.")
    existing = source_rosters(view).get(nation, {})
    row = validate_source_roster({**existing, "nation": nation, "cities": cities, "gauge": gauge, "complete": complete,
                                  "citation": citation.strip(), "required_peers": required_peers},
                                 lambda key: field_site(key, view.canonical_hex_key))
    prior_cities = {tuple(city["site"]): city for city in existing.get("cities", ())}
    for city in row["cities"]:
        site = tuple(city["site"])
        if site[0] not in view.board_records or not is_playable_hex(*site) or (site not in view.map_definitions and site not in view.hexes):
            raise ValueError("Choose a mapped homeland location for each city or named source.")
        home = _home_nation(site, view.map_definitions.get(site, {}))
        if home and source_nation(home) != nation and not city.get("external"):
            raise ValueError(f"{city['name']} is in another nation's starting territory.")
        for key, value in prior_cities.get(site, {}).items():
            if key not in ("external", "external_owned"):
                city.setdefault(key, value)
    if row != existing:
        append_event(view.action_history, SOURCE_ROSTER, row, f"Reviewed {nation.title()} national supply sources")
        view.history_changed.emit()
    return row


def national_supply_gauge(view, nation):
    row = source_rosters(view).get(source_nation(nation))
    return row["gauge"] if row else NATIONAL_GAUGES.get(source_nation(nation))


def _roster_supply_status(view, row, site, side):
    sites = {tuple(city["site"]): city["name"].casefold() for city in row["cities"]}
    cities, capital, designated = {}, None, set()
    for record in row["cities"]:
        key = tuple(record["site"])
        name = sites[key]
        city = cities.setdefault(name, {"size": record["size"], "owners": []})
        owner = _friendly_owner(view, key, side, neutral_nation=row["nation"] if side == "neutral" else None)
        if record.get("external") and not record["external_owned"]:
            owner = False
        city["owners"].append(owner)
        if record["capital"]:
            capital = name
        if record["designated"]:
            designated.add(name)
    for city in cities.values():
        owners = city.pop("owners")
        city["friendly"] = False if False in owners else None if None in owners else True
    candidate = sites.get(site)
    options = {"capital": capital, "roster_complete": row["complete"], "political_rules_checked": True,
               "political_rule": (designated, row["required_peers"]) if row["required_peers"] is not None else None}
    initial = source_eligibility(candidate, cities, set(), **options)
    if initial[0] != "unknown" or candidate is None or cities[candidate]["friendly"] is not True:
        return initial
    peers = {key: city for key, city in sites.items() if city != candidate and cities[city]["friendly"] is True}
    linked, complete = _rail_linked_cities(view, site, side, row["gauge"], peers, None,
                                         neutral_nation=row["nation"] if side == "neutral" else None,
                                         report_completeness=True)
    return source_eligibility(candidate, cities, {frozenset((candidate, peer)) for peer in linked},
                              rail_complete=complete, **options)


def _rail_linked_cities(view, site, side, gauge, peer_sites, required, *, neutral_nation=None,
                        report_completeness=False, rail_stage=None, allowed_site=None):
    """Return distinct rail-linked peer cities using current campaign conditions."""
    if not peer_sites and not report_completeness:
        return set()
    rail = RailNetwork(view)
    found, reached = set(), {site}
    pending = deque([site])
    complete = True
    while pending and (required is None or len(found) < required):
        start = pending.popleft()
        if report_completeness and getattr(view, "map_definitions", {}).get(start, {}).get("transport_review_status") != "Verified":
            complete = False
        for end, kind in rail.links.get(start, ()):
            if end in reached or (allowed_site is not None and not allowed_site(end)):
                continue
            owner = _friendly_owner(view, end, side, neutral_nation=neutral_nation)
            if owner is None:
                complete = False
            if owner is not True:
                continue
            use = reviewed_supply_rail_use(rail, start, end, kind)
            if use is None or use.pending:
                complete = False
            if use is None or use.supply or use.gauge != gauge:
                continue
            if rail_stage is not None and (use.stage != rail_stage or use.movement or use.movement_cost != (4 if rail_stage else 1)):
                continue
            if end in peer_sites:
                found.add(peer_sites[end])
            reached.add(end)
            pending.append(end)
    return (found, complete) if report_completeness else found


def reviewed_supply_rail_use(rail, start, end, kind, *, support_side=None):
    segment = rail_segment(start, end, kind)
    if segment in SWEDISH_SAVED_GAUGE_CONFLICTS:
        crossing = SWEDISH_NORTHERN_CROSSINGS[rail_segment(start, end, "Low Capacity Railway")]
        return rail.state.use(start, end, kind, crossing=crossing, printed_bridge="intact", printed_gauge="standard")
    crossing = _REVIEWED_CROSSINGS.get(segment)
    if crossing:
        return rail.state.use(start, end, kind, crossing=crossing, printed_bridge="intact")
    if rail.reviewed(start, end):
        return rail.use(start, end, kind, support_side=support_side) if support_side else rail.use(start, end, kind)
    return None


def _home_city_sites(view, nation):
    known = _SOVIET_CITIES if nation == "soviet union" else AXIS_SOURCE_CITIES.get(nation, {})
    sites = {}
    for key, props in view.map_definitions.items():
        if _home_nation(key, props) != nation:
            continue
        if key in known:
            name, size = known[key]
        elif "Verified" in (props.get("review_status"), props.get("details_review_status")):
            settlement = props.get("settlement") or {}
            name, size = settlement.get("name"), settlement.get("type")
        else:
            continue
        if name and size in ("Great City", "Major City", "Small City"):
            sites[key] = nationality_key(name), size
    return sites


def _default_supply_status(view, nation, site, side):
    props = view.map_definitions.get(site, {})
    homeland = _home_nation(site, props)
    if homeland and homeland != nation:
        return "ineligible", "A foreign hex cannot serve as this nation's own national source."

    sites = _home_city_sites(view, nation)
    candidate, _ = sites.get(site, (None, None))
    cities = {}
    for key, (city, size) in sites.items():
        row = cities.setdefault(city, {"size": size, "owners": []})
        if size in ("Great City", "Major City"):
            row["size"] = size
        row["owners"].append(_friendly_owner(view, key, side))
    for row in cities.values():
        owners = row.pop("owners")
        row["friendly"] = False if False in owners else None if None in owners else True

    majors = sum(city["size"] in ("Major City", "Great City") for city in cities.values())
    # The installed sheet shows both Bulgarian home Major Cities. Its
    # Small Cities cannot affect the threshold while both are in the roster.
    roster_complete = nation == "bulgaria" and AXIS_SOURCE_CITIES["bulgaria"].keys() <= sites.keys()
    evidence = {"roster_complete": roster_complete, "political_rules_checked": True}
    initial = source_eligibility(candidate, cities, set(), **evidence)
    if initial[0] == "ineligible":
        return initial
    if candidate is None or not cities[candidate]["friendly"] or (majors < 3 and not roster_complete):
        return "manual", initial[1]

    peers = {key: city for key, (city, _) in sites.items() if city != candidate
             and cities[city]["friendly"] and cities[city]["size"] in ("Major City", "Great City")}
    linked = _rail_linked_cities(view, site, side, NATIONAL_GAUGES[nation], peers, min(majors - 1, 2))
    links = {frozenset((candidate, city)) for city in linked}
    status, reason = source_eligibility(candidate, cities, links, **evidence)
    return ("manual" if status == "unknown" else status), reason


def national_supply_status(view, nation, site, side, *, general_supply=False):
    """Return a ruling for a supported national source, or None for manual review."""
    label = nationality_key(nation or "")
    nation_id = source_nation(label)
    if general_supply and nation_id == "slovakia" and side == "axis" and _home_nation(site, view.map_definitions.get(site, {})) == "germany":
        status, reason = national_supply_status(view, "germany", site, side)
        return status, (f"German General Supply for Slovak forces. {reason} "
                        "Confirm applicable restrictions east of the Inter-Polish Border (R16a 17.C.4.e.viii).")
    if row := source_rosters(view).get(nation_id):
        return _roster_supply_status(view, row, site, side)
    if home := _DEFAULT_SOURCE_NATIONS.get(label):
        return _default_supply_status(view, home, site, side)
    if label in ("sweden", "swedish"):
        return _named_supply_status(view, site, side, SWEDISH_SOURCES, 2, "standard", neutral_nation="sweden")
    if label in ("finland", "finnish"):
        return _named_supply_status(view, site, side, FINNISH_SOURCES, 1, "broad")
    return None


def _named_supply_status(view, site, side, sources, required, gauge, *, neutral_nation=None):
    cities = {key: {"friendly": _friendly_owner(view, key, side, neutral_nation=neutral_nation)}
              for key in sources}
    rule = (sources, required)
    initial = source_eligibility(site, cities, set(), political_rule=rule)
    if site not in cities or cities[site]["friendly"] is not True:
        return initial

    peers = {key: key for key, city in cities.items() if key != site and city["friendly"]}
    linked = _rail_linked_cities(view, site, side, gauge, peers, required, neutral_nation=neutral_nation)
    links = {frozenset((site, peer)) for peer in linked}
    return source_eligibility(site, cities, links, political_rule=rule)
