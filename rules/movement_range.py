"""Least-cost routes over the map's existing movement checks.

This module adds no terrain rules; callers supply neighbors and edge costs.
"""
from fractions import Fraction
from heapq import heappop, heappush


def reachable_routes(start, budget, neighbors, edge_cost, *, allow_first_hex=False):
    """Return affordable routes; an edge cost is (MP, estimated) or None.

    The caller can retain its existing R16a 7.C.2.a one-hex minimum exception.
    Such an over-budget first hex spends the remaining allowance and cannot
    extend a route (R16a 7.C.2.a, printed p38 / PDF p40).
    """
    budget = Fraction(budget)
    routes = {start: {"cost": Fraction(0), "path": [start], "steps": [], "estimated": False}}
    pending = [(Fraction(0), False, start)]
    while pending:
        spent, estimated, source = heappop(pending)
        if (spent, estimated) != (routes[source]["cost"], routes[source]["estimated"]):
            continue
        if spent > budget or routes[source].get("minimum_move"):
            continue
        for destination, side in neighbors(source):
            edge = edge_cost(source, destination, side)
            if edge is None:
                continue
            cost, step_estimated = edge
            cost = Fraction(cost)
            if cost <= 0:
                raise ValueError("Movement edges must have positive costs.")
            total, uncertain = spent + cost, estimated or step_estimated
            minimum_move = total > budget
            if minimum_move and not (allow_first_hex and source == start):
                continue
            terrain_cost = total
            if minimum_move:
                total = max(Fraction(0), budget)
            previous = routes.get(destination)
            if previous and (previous["cost"], previous["estimated"]) <= (total, uncertain):
                continue
            routes[destination] = {
                "cost": total, "path": routes[source]["path"] + [destination],
                "steps": routes[source]["steps"] + [{
                    "spent": str(total - spent), "terrain_cost": str(cost), "estimated": step_estimated,
                }],
                "estimated": uncertain,
                "minimum_move": minimum_move, "terrain_cost": terrain_cost,
            }
            heappush(pending, (total, uncertain, destination))
    return routes
