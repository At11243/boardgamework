"""Isolation and reopening evidence for the C16 p35 Great City bonus."""

from collections import deque

from game.national_supply import national_supply_status, source_candidates
from maps.mapping_fields import details_component_verified
from rules.campaign_victory import VICTORY_EVENT
from rules.resources import ownership_changes
from rules.sides import nationality_key


def great_city_footprint(view, site):
    def city(key):
        fields = view.map_definitions.get(key, {})
        settlement = fields.get("settlement") or {}
        if details_component_verified(fields) and settlement.get("type") == "Great City":
            return (settlement.get("name") or "").strip()
        return ""

    name = city(site)
    if not name:
        raise ValueError("Select a verified named Great City.")
    pending, footprint = deque([site]), {site}
    while pending:
        key = pending.popleft()
        for neighbor, _ in view.movement_neighbors(key, {}):
            if neighbor not in footprint and city(neighbor).casefold() == name.casefold():
                pending.append(neighbor)
                footprint.add(neighbor)
    if any(view.hexes.get(key, {}).get("owner_side") != "allied" for key in footprint):
        raise ValueError("The Allies must hold every reviewed hex of the Great City.")
    return name, sorted(footprint)


def pending_city_isolation(entries, name, footprint):
    sites = {tuple(site) for site in footprint}
    for entry in reversed(entries):
        if any(tuple(change["key"]) in sites and change["after"] != "allied" for change in ownership_changes(entry)):
            return None
        if entry["kind"] != VICTORY_EVENT:
            continue
        row = entry["payload"]
        if (row["operation"] in ("isolate_city", "reopen_city") and row["name"].casefold() == name.casefold()
                and {tuple(site) for site in row["sites"]} == sites):
            return entry if row["operation"] == "isolate_city" else None
    return None


def city_supply_loc(view, site, nation, source):
    if (national_supply_status(view, nation, source, "allied", general_supply=True) or (None,))[0] != "eligible":
        raise ValueError("Select an eligible Allied National Supply Source.")
    trace = view.trace_counter_supply(None, source, national_source=True, site_nation=nation,
                                      target_override=site, allowance=6)
    if not trace.found or not trace.loc_path:
        raise ValueError(f"The Great City still lacks a verified General Supply route.\n{trace.report}")
    return {"source": list(source), "nation": nation, "loc": [list(key) for key in trace.loc_path],
            "msr": [list(key) for key in trace.path], "cost": str(trace.cost)}


def city_has_known_los(view, footprint):
    nations = (nationality_key(record["name"]) for record in view.campaign_identity().nations_on("allied"))
    for nation in nations:
        for source in source_candidates(view, nation):
            if (national_supply_status(view, nation, source, "allied", general_supply=True) or (None,))[0] != "eligible":
                continue
            for site in footprint:
                if (view.trace_counter_supply(None, source, national_source=True, site_nation=nation,
                                              target_override=site, allowance=6).found
                        or view.trace_counter_supply(None, source, route_kind="los", los_origin=True, site_nation=nation,
                                                     target_override=site).found):
                    return True
    return False
