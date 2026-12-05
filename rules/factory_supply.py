"""National and isolated factory output under R16a 4.F.3."""

from collections import defaultdict
from fractions import Fraction

from rules.foundations import to_fraction
from rules.replacements import ground_factory_credits

PRODUCTION_EVENTS = ("soviet_factory_srp", "soviet_factory_arp")


def factory_replacement_site(row, *, air):
    return tuple(row["site"] if air else row["counter_change"]["after"]["hex_key"])


def isolated_factory_stocks(entries, row, cost, *, air=False):
    identity = ("side", "nation", "service", "model") if air else ("side", "nation", "service")
    scope = tuple(row[field] for field in identity)
    turn = row["window"][:2] if air else row["player_turn"]
    production, rebuild = (PRODUCTION_EVENTS[1], "air_rebuild") if air else (PRODUCTION_EVENTS[0], "replacement_rebuild")
    stocks = defaultdict(lambda: dict.fromkeys(cost, Fraction()))
    for entry in entries:
        kind = entry["kind"]
        if kind not in (production, rebuild):
            continue
        previous = entry["payload"]
        if tuple(previous.get(field) for field in identity) != scope:
            continue
        if kind == production:
            if previous.get("isolated_since") is None or previous["player_turn"] > turn:
                continue
            credits = {"arp": to_fraction(previous["amount"])} if air else ground_factory_credits(previous)
            for branch, amount in credits.items():
                if branch in cost:
                    stocks[tuple(previous["site"])][branch] += amount
        else:
            for draw in previous.get("local_factory_draws", ()):
                balance = stocks[tuple(draw["path"][0])]
                for branch in cost:
                    balance[branch] -= to_fraction(draw["paid"].get(branch, 0))
    return stocks


def factory_spending_plan(stocks, target, cost, paths):
    remaining = dict(cost)
    draws = []
    seen = set()
    for path in paths:
        sites = tuple(map(tuple, path))
        if not sites or sites[-1] != target or sites[0] in seen or len(set(sites)) != len(sites):
            raise ValueError("Each factory draw needs its own direct route to the replacement hex.")
        seen.add(sites[0])
        paid = {}
        for branch, stock in stocks.get(sites[0], {}).items():
            amount = min(stock, remaining[branch])
            if amount > 0:
                remaining[branch] -= amount
                paid[branch] = str(amount)
        if paid:
            draws.append({"path": [list(site) for site in sites], "paid": paid})
    return remaining, draws


def charge_isolated_factory(entries, row, cost, *, air=False):
    if "local_factory_draws" not in row:
        return cost
    draws = row["local_factory_draws"]
    stocks = isolated_factory_stocks(entries, row, cost, air=air)
    remaining, expected = factory_spending_plan(stocks, factory_replacement_site(row, air=air), cost,
                                                (draw["path"] for draw in draws))
    if not draws or draws != expected:
        raise ValueError("Replacement spending must match the factory stock on its recorded supply routes.")
    return remaining


def factory_supply_scale(row):
    since = row.get("isolated_since")
    if since is None:
        return Fraction(1)
    turn = row["player_turn"][0]
    if type(since) is not int or not 1 <= since <= turn or not row.get("site"):
        raise ValueError("Review the Game Turn isolation began for this on-map factory.")
    return Fraction(1, 8) if turn < since + 8 else Fraction()


def captured_factory_last_connection(entries, unit_id, capture_id, site):
    return next((entry for entry in reversed(entries) if entry["kind"] in PRODUCTION_EVENTS
                 and (row := entry["payload"])["unit_id"] == unit_id and row.get("capture_id") == capture_id
                 and tuple(row.get("site", ())) == tuple(site)
                 and row.get("isolated_since") is None), None)


def validate_factory_supply_history(entries, row):
    since = row.get("isolated_since")
    if since is None:
        return
    if capture_id := row.get("capture_id"):
        linked = captured_factory_last_connection(entries, row["unit_id"], capture_id, row["site"])
        if not linked or row.get("isolated_link_id") != linked["action_id"] or since <= linked["payload"]["player_turn"][0]:
            raise ValueError("Captured factory isolation must follow a connected production posting for this capture.")
        if any(entry["kind"] in PRODUCTION_EVENTS and (prior := entry["payload"])["unit_id"] == row["unit_id"]
               and prior.get("isolated_link_id") == linked["action_id"] and prior.get("isolated_since") != since
               for entry in entries):
            raise ValueError("Keep the recorded isolation start until another connected posting restores the link.")
    for entry in reversed(entries):
        if entry["kind"] not in PRODUCTION_EVENTS or entry["payload"]["unit_id"] != row["unit_id"]:
            continue
        prior = entry["payload"]
        if prior.get("isolated_since") is not None and since != prior["isolated_since"] and since <= prior["player_turn"][0]:
            raise ValueError("Keep the reviewed start of this factory's isolation until its supply is restored.")
        if prior.get("isolated_since") is None and since <= prior["player_turn"][0]:
            raise ValueError("The factory was still connected at the proposed start of isolation.")
        break
