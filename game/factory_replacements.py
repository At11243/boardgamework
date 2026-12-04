"""Use isolated factory output along a current, direct supply trace."""

from rules.factory_supply import factory_replacement_site, factory_spending_plan, isolated_factory_stocks


def stage_factory_draws(view, entries, row, cost, *, air=False):
    site = factory_replacement_site(row, air=air)
    stocks = isolated_factory_stocks(entries, row, cost, air=air)
    paths = []
    for source, stock in stocks.items():
        if not any(amount > 0 and cost[branch] > 0 for branch, amount in stock.items()):
            continue
        if view.hexes.get(source, {}).get("owner_side") != row["side"]:
            continue
        if source == site:
            paths.append((site,))
        else:
            trace = view.trace_counter_supply(None, source, route_kind="los", target_override=site,
                                              factory_nation=row["nation"])
            if trace.los_path:
                paths.append(trace.los_path)
    remaining, draws = factory_spending_plan(stocks, site, cost, sorted(paths, key=lambda path: (len(path), path)))
    if not draws:
        raise ValueError("No matching isolated factory stock can trace a direct Line of Supply to this hex.")
    return remaining, draws
