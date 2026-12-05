"""Verified rail-and-river links between Soviet industrial plants."""

from collections import deque

from game.river_movement import inland_river_waterway


def mixed_factory_paths(view, routes, origin, destinations, enemies):
    """Find freight routes with one handoff at a verified port."""
    rail = routes.rail
    found, river_edges, port_sites = {}, {}, {}

    def friendly(site):
        return view.hexes.get(site, {}).get("owner_side") == "allied" and site not in enemies

    def navigable(edge):
        if edge not in river_edges:
            allowed = all(friendly(site) for site in edge)
            if allowed:
                try:
                    inland_river_waterway(view, routes, edge, False, shoreline=True)
                except ValueError:
                    allowed = False
            river_edges[edge] = allowed
        return river_edges[edge]

    def port(site):
        if site not in port_sites:
            port_sites[site] = routes.port(site)
        return port_sites[site]

    seeds = [("rail", origin, False),
             *(("river", edge, False) for edge in routes.river_sides(origin, False) if navigable(edge))]
    pending = deque(seeds)
    previous = dict.fromkeys(seeds)

    def add(state, parent):
        if state not in previous:
            previous[state] = parent
            pending.append(state)

    while pending and destinations - found.keys():
        state = pending.popleft()
        mode, location, switched = state
        banks = (location,) if mode == "rail" else location
        for end in banks:
            if switched and end in destinations and end not in found:
                path = [state]
                while parent := previous[path[-1]]:
                    path.append(parent)
                path.reverse()
                rail_path = [list(node) for label, node, _ in path if label == "rail"]
                water = [[list(bank) for bank in node] for label, node, _ in path if label == "river"]
                if len(rail_path) >= 2:
                    rail_link = rail_path[-1] if path[0][0] == "rail" else rail_path[0]
                    found[end] = {"first": path[0][0], "transfer": rail_link, "rail_path": rail_path,
                                  "river_edges": water, "destination": list(end)}
        if mode == "rail":
            for end, kind in rail.links.get(location, ()):
                if friendly(end) and rail.reviewed(location, end) and not rail.use(location, end, kind).supply:
                    add(("rail", end, switched), state)
            if not switched and location != origin and port(location):
                for edge in routes.river_sides(location, False):
                    if navigable(edge):
                        add(("river", edge, True), state)
        else:
            for neighbor in routes.linked_sides(location, False):
                if navigable(neighbor):
                    add(("river", neighbor, switched), state)
            if not switched:
                for bank in banks:
                    if bank != origin and port(bank):
                        add(("rail", bank, True), state)
    return found


def validate_mixed_engine_routes(raw, origin, engines, site_key):
    """Check saved link endpoints without reinterpreting the current map."""
    if not isinstance(raw, dict) or not raw or set(raw) - set(engines) or origin is None:
        raise ValueError("Record mixed routes only for connected engine factories with an on-map producer.")
    source = list(site_key(origin))
    normalized = {}
    for uid, row in raw.items():
        if not isinstance(row, dict):
            raise ValueError("Review the railway, river reaches and transfer port.")
        rail, water = row.get("rail_path"), row.get("river_edges")
        if (row.get("first") not in ("rail", "river") or not isinstance(rail, list) or len(rail) < 2
                or not isinstance(water, list) or not water
                or any(not isinstance(edge, list) or len(edge) != 2 for edge in water)):
            raise ValueError("A mixed factory route needs a railway and continuous navigable river reaches.")
        transfer, destination = (list(site_key(row.get(key))) for key in ("transfer", "destination"))
        rail = [list(site_key(site)) for site in rail]
        water = [[list(site_key(site)) for site in edge] for edge in water]
        if row["first"] == "rail":
            connects = rail[0] == source and rail[-1] == transfer and transfer in water[0] and destination in water[-1]
        else:
            connects = source in water[0] and transfer in water[-1] and rail[0] == transfer and rail[-1] == destination
        if (not connects or source == transfer or destination == transfer or source == destination
                or any(a == b for a, b in water)
                or any(not any(bank in b for bank in a) for a, b in zip(water, water[1:]))):
            raise ValueError("Connect the producer and engine factory through the reviewed transfer port.")
        normalized[uid] = {"first": row["first"], "transfer": transfer, "destination": destination,
                           "rail_path": rail, "river_edges": water}
    return normalized
