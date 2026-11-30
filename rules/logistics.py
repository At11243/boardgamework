"""Exact location-based Continental LP and GSP accounting (R16a 15.S–T)."""

from fractions import Fraction

from .foundations import to_fraction


def supply_stock_key(payload):
    return payload["side"], payload["nation"], tuple(payload["hex_key"])


def logistics_delta(payload):
    """Return changes to LP thirds and GSP from the recorded operation."""
    operation = payload.get("operation")
    if operation == "receipt":
        lp, gsp = payload.get("lp_thirds"), to_fraction(payload.get("gsp"))
        if type(lp) is not int or lp < 0 or gsp < 0 or not (lp or gsp):
            raise ValueError("Enter a positive receipt of LP thirds or GSP.")
        return lp, gsp
    if operation == "convert":
        lp = payload.get("lp_thirds")
        if type(lp) is not int or lp < 1:
            raise ValueError("Convert at least one third of an LP.")
        return -lp, Fraction(7 * lp)
    if operation == "army_lp":
        return -1, Fraction(0)
    if operation == "hq_offensive":
        return 0, Fraction(0)
    if operation in ("gsp_general", "gsp_offensive"):
        points = to_fraction(payload.get("gsp"))
        if points <= 0:
            raise ValueError("GSP spending requires positive stacking points.")
        return 0, -points
    raise ValueError("Unknown supply ledger operation.")


def supply_balances(entries):
    """Replay a history prefix. A negative stock indicates an invalid transaction."""
    stock = {}
    army_allocations, terminal_allocations = {}, {}
    army_corps, corps_army, corps_hexes = {}, {}, {}
    for entry in entries:
        if entry["kind"] == "water_cargo":
            record = entry["payload"]
            sender = (record["side"], record["nation"], tuple(record["origin"]))
            recipient = (record["side"], record["nation"], tuple(record["destination"]))
            old_lp, old_gsp = stock.get(sender, (0, Fraction(0)))
            lp, gsp = record["lp_thirds"], to_fraction(record["gsp"])
            if old_lp < lp or old_gsp < gsp:
                raise ValueError("The departure port has insufficient LP or GSP.")
            stock[sender] = old_lp - lp, old_gsp - gsp
            dest_lp, dest_gsp = stock.get(recipient, (0, Fraction(0)))
            stock[recipient] = dest_lp + lp, dest_gsp + gsp
        if entry["kind"] == "supply_logistics":
            record = entry["payload"]
            key = supply_stock_key(record)
            if record["operation"] == "army_lp":
                window = tuple(record["player_turn"])
                army = window, record["army_id"]
                terminal = window, record["terminal_id"]
                if army in army_allocations:
                    raise ValueError("That Army HQ already has an LP allocation this Player Turn.")
                if terminal_allocations.get(terminal, 0) >= 3:
                    raise ValueError("This terminal has already allocated Offensive Supply to three Army HQs this Player Turn.")
                army_allocations[army] = key, record["terminal_id"]
                terminal_allocations[terminal] = terminal_allocations.get(terminal, 0) + 1
            elif record["operation"] == "hq_offensive":
                window = tuple(record["player_turn"])
                army = window, record["army_id"]
                if army_allocations.get(army) != (key, record["terminal_id"]):
                    raise ValueError("That Army HQ needs a current LP allocation from this stockpile.")
                corps_id = record.get("corps_id")
                if corps_id is not None:
                    corps = window, corps_id
                    if corps_army.setdefault(corps, army) != army:
                        raise ValueError("This Corps HQ is already drawing Offensive Supply from another Army HQ.")
                    assignments = army_corps.setdefault(army, set())
                    assignments.add(corps_id)
                    if len(assignments) > 4:
                        raise ValueError("An Army HQ can supply at most four Corps HQs.")
                    affected = corps_hexes.setdefault(corps, set())
                    affected.add(tuple(record["counter_changes"][0]["after"]["hex_key"]))
                    if len(affected) > 4:
                        raise ValueError("A Corps HQ can provide Offensive Supply to at most four hexes.")
            before_lp, before_gsp = stock.get(key, (0, Fraction(0)))
            lp, gsp = logistics_delta(record)
            balance = before_lp + lp, before_gsp + gsp
            if min(balance) < 0:
                raise ValueError("The selected stockpile has insufficient LP or GSP.")
            stock[key] = balance
    return stock
