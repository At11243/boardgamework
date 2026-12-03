"""Least-cost routes over the map's existing movement checks.

This module adds no terrain rules; callers supply neighbors and edge costs.
"""
from fractions import Fraction
from heapq import heappop, heappush


def reachable_routes(start, budget, neighbors, edge_cost, *, allow_first_hex=False, crossings=None):
    """Return affordable routes; an edge cost is (MP, estimated) or None.

    The caller can retain its existing R16a 7.C.2.a one-hex minimum exception.
    Such an over-budget first hex spends the remaining allowance and cannot
    extend a route (R16a 7.C.2.a, printed p38 / PDF p40).
    A crossing supplies a complete path and its individual edge costs. Intermediate
    hexes are transit-only, and the full cost must fit the movement budget.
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
        edges = [([destination], [edge]) for destination, side in neighbors(source)
                 if (edge := edge_cost(source, destination, side)) is not None]
        if crossings is not None:
            edges.extend(crossings(source))
        for path, legs in edges:
            destination = path[-1]
            if any(cost <= 0 for cost, _ in legs):
                raise ValueError("Movement edges must have positive costs.")
            cost = sum((Fraction(amount) for amount, _ in legs), Fraction(0))
            total, uncertain = spent + cost, estimated or any(flag for _, flag in legs)
            minimum_move = total > budget
            if minimum_move and not (allow_first_hex and source == start and len(path) == 1):
                continue
            terrain_cost = total
            if minimum_move:
                total = max(Fraction(0), budget)
            previous = routes.get(destination)
            if previous and (previous["cost"], previous["estimated"]) <= (total, uncertain):
                continue
            steps = [{"spent": str(total - spent if minimum_move else amount),
                      "terrain_cost": str(amount), "estimated": flag} for amount, flag in legs]
            routes[destination] = {
                "cost": total, "path": routes[source]["path"] + path,
                "steps": routes[source]["steps"] + steps,
                "estimated": uncertain,
                "minimum_move": minimum_move, "terrain_cost": terrain_cost,
            }
            heappush(pending, (total, uncertain, destination))
    return routes
