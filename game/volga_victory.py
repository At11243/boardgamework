"""Evidence for the C16 p35 Volga corridor award."""

from maps.mapping_fields import details_component_verified, terrain_component_verified
from rules.campaign_victory import VICTORY_EVENT, VICTORY_FIRST, VICTORY_LAST, victory_award, victory_date
from rules.foundations import to_fraction
from rules.port_capture import port_capture


def pending_volga_review(entries, traffic_side):
    for entry in reversed(entries):
        if entry["kind"] != VICTORY_EVENT:
            continue
        row = entry["payload"]
        if row.get("traffic_side") == traffic_side and row["operation"] in ("review_volga", "cut_volga"):
            return entry if row["operation"] == "review_volga" else None
    return None


def reviewed_volga_ends(view, sites):
    if len(sites) != 2:
        raise ValueError("Choose a reviewed Astrakhan hex and a reviewed Moscow hex.")
    ends = {}
    for site in sites:
        fields = view.map_definitions.get(site, {})
        name = str((fields.get("settlement") or {}).get("name") or "").strip().casefold()
        if details_component_verified(fields) and name in ("astrakhan", "moscow"):
            ends[name] = site
    if len(ends) != 2:
        raise ValueError("Choose a reviewed Astrakhan hex and a reviewed Moscow hex.")
    return ends["astrakhan"], ends["moscow"]


def volga_routes(view, ends, side, *, restored_bank=None):
    from game.rail_work import rail_influence_issue
    from game.water_transport import WaterRoutes, shortest_route

    routes = WaterRoutes(view)
    definitions = view.load_unit_definitions_lookup()
    enemies = view.enemy_ground_hexes(side, definitions)
    occupants, checked = {}, {}
    for unit in view.units.values():
        bank = unit["hex_key"]
        if restored_bank is not None and bank == restored_bank and view.campaign_unit_side(definitions.get(unit["type_id"])) != side:
            continue
        occupants.setdefault(bank, []).append(unit)

    def clear_influence(bank):
        level = view.get_hex_ezoi_level(bank, side, supply_evidence=(definitions, occupants))
        return level not in ("Full", "Unknown") or not rail_influence_issue(view, bank, side, definitions, occupants)

    def passable(bank):
        if bank not in checked:
            fields = view.map_definitions.get(bank, {})
            frozen = (view.evaluate_hex_weather(bank).get("value") or {}).get("frozen_tier")
            controller = view.hexes.get(bank, {}).get("owner_side")
            checked[bank] = (terrain_component_verified(fields) and fields.get("surface") in ("Land", "Mixed land/water")
                             and frozen is not None and frozen < 2
                             and (bank == restored_bank or controller == side and bank not in enemies)
                             and clear_influence(bank))
        return checked[bank]

    def allowed(edge):
        return all(passable(bank) for bank in edge)

    start, end = ends
    seeds = sorted(edge for edge in routes.river_sides(start, False) if allowed(edge))
    return shortest_route(seeds, lambda edge: end in edge,
                          lambda edge: (reach for reach in routes.linked_sides(edge, False) if allowed(reach)))


def current_volga_occupation(entries, review, site):
    prior = entries.index(review)
    capture = port_capture(entries[prior + 1:], site)
    if not capture or capture[1] == review["payload"]["traffic_side"]:
        return None
    return capture


def record_volga_review(view, entries, row, side, sites):
    if side not in ("axis", "allied"):
        raise ValueError("Choose the side whose traffic used the Volga corridor.")
    review = pending_volga_review(entries, side)
    row["traffic_side"] = side
    if row["operation"] == "review_volga":
        if review:
            raise ValueError("This side already has an active review of the open Volga corridor.")
        ends = reviewed_volga_ends(view, sites)
        route = volga_routes(view, ends, side)
        if not route:
            raise ValueError("The corridor needs continuous verified navigation, friendly banks, and resolved weather and influence.")
        row.update(ends=[list(site) for site in ends], route=[[list(bank) for bank in edge] for edge in route])
        return "Reviewed open Volga corridor"
    if not review:
        raise ValueError("Review the open Volga corridor before recording a cut.")
    site = view.selected_hex_key
    capture = current_volga_occupation(entries, review, site)
    if (not capture or view.hexes.get(site, {}).get("owner_side") != capture[1]
            or not any(list(site) in edge for edge in review["payload"]["route"])):
        raise ValueError("Select a bank of the reviewed corridor newly captured in play by the opposing side.")
    ends = tuple(tuple(end) for end in review["payload"]["ends"])
    if volga_routes(view, ends, side):
        raise ValueError("A verified alternate river path still connects Astrakhan and Moscow.")
    if not volga_routes(view, ends, side, restored_bank=site):
        raise ValueError("Restoring this bank must reopen the corridor. Check ice, influence and other blockages.")
    row.update(side=capture[1], site=list(site), capture_id=capture[0], review_id=review["action_id"],
               points=str(victory_award("cut_volga", capture[1], row["date"], 1)))
    return f"Volga corridor cut · {row['points']} VP"


def validate_volga_review(row, site_key):
    traffic = row.get("traffic_side")
    if traffic not in ("axis", "allied") or not VICTORY_FIRST <= victory_date(row.get("date")) <= VICTORY_LAST:
        raise ValueError("Record the side using the Volga corridor during the standalone campaign.")
    if row["operation"] == "review_volga":
        ends, route = row.get("ends"), row.get("route")
        if (not isinstance(ends, list) or len(ends) != 2 or not isinstance(route, list) or not route
                or any(not isinstance(edge, list) or len(edge) != 2 for edge in route)
                or {"side", "points", "capture_id", "review_id"} & row.keys()):
            raise ValueError("Record the two endpoints and a continuous open Volga corridor.")
        start, end = (site_key(key) for key in ends)
        edges = [frozenset(site_key(key) for key in edge) for edge in route]
        if (start == end or start not in edges[0] or end not in edges[-1] or len(set(edges)) != len(edges)
                or any(len(edge) != 2 for edge in edges)
                or any(len(first & second) != 1 for first, second in zip(edges, edges[1:]))):
            raise ValueError("The recorded river reaches must connect both corridor endpoints.")
        return {**row, "ends": [list(start), list(end)], "route": [[list(bank) for bank in sorted(edge)] for edge in edges]}
    if (row.get("side") == traffic
            or any(not isinstance(row.get(key), str) or not row[key] for key in ("capture_id", "review_id"))
            or to_fraction(row.get("points")) != victory_award("cut_volga", row.get("side"), row["date"], 1)):
        raise ValueError("Link the reviewed Volga corridor and the enemy occupation to the printed 20 VP award.")
    return {**row, "site": list(site_key(row.get("site")))}
