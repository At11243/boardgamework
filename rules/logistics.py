"""Exact location-based Continental LP and GSP accounting (R16a 15.S–T)."""

from fractions import Fraction

from .foundations import to_fraction
from .national_politics import campaign_month, swedish_transit_charge
from .soviet_rail import SOVIET_FACTORY_COMMISSION


_ITALIAN_EXTRA_LP_DATES = {(1942, 6, "I"), (1942, 8, "I"), (1942, 10, "I"), (1942, 12, "II"),
                           (1943, 2, "I"), (1943, 4, "I")}


def italian_ob_lp_thirds(turn):
    """Show the listed standard allotment for a confirmed Italian receipt."""
    year, month, half = (turn[field] for field in ("year", "month", "half"))
    if (year, month) < (1941, 7):
        return 0
    # Minor Axis OB p19 lists June I 1943, while pp21–22 direct
    # all remaining ground forces to withdraw starting May I.
    if (year, month) >= (1943, 5):
        return None
    return 1 + int((year, month, half) in _ITALIAN_EXTRA_LP_DATES)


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
    arrivals = {}
    swedish_transit = {}
    army_allocations, terminal_allocations = {}, {}
    army_corps, corps_army, corps_hexes = {}, {}, {}
    for entry in entries:
        if entry["kind"] == SOVIET_FACTORY_COMMISSION:
            row = entry["payload"]
            key = "allied", "soviet union", tuple(row["site"])
            lp, gsp = stock.get(key, (0, Fraction()))
            if lp < row["lp_thirds"]:
                raise ValueError("Factory combination requires one Soviet LP at its destination city.")
            stock[key] = lp - row["lp_thirds"], gsp
        if entry["kind"] == "swedish_transit":
            row = entry["payload"]
            month = campaign_month(row)
            used = swedish_transit.get(month, Fraction()) + swedish_transit_charge(row)
            if used > 5:
                raise ValueError("The German monthly Swedish transit allowance has been spent.")
            swedish_transit[month] = used
            if not row["lp_thirds"]:
                continue
            origin = "axis", "germany", tuple(row["origin"])
            destination = "axis", "germany", tuple(row["destination"])
            lp, gsp = stock.get(origin, (0, Fraction()))
            if lp < row["lp_thirds"]:
                raise ValueError("The Norwegian departure stockpile has insufficient German LP.")
            stock[origin] = lp - row["lp_thirds"], gsp
            lp, gsp = stock.get(destination, (0, Fraction()))
            stock[destination] = lp + row["lp_thirds"], gsp
        if entry["kind"] == "coastal_supply" and entry["payload"]["operation"] == "gsp":
            row = entry["payload"]
            key = row["side"], row["nation"], tuple(row["site"])
            lp, gsp = stock.get(key, (0, Fraction()))
            if gsp < 1:
                raise ValueError("The coastal battery requires one GSP at its hex.")
            stock[key] = lp, gsp - 1
        if entry["kind"] in ("naval_cargo", "river_cargo"):
            row = entry["payload"]
            cargo = row["cargo"]
            if cargo.get("kind") == "stock":
                key = (row["side"], cargo["nation"], tuple(row["site"]))
                lp, gsp = stock.get(key, (0, Fraction()))
                stamp = (*key, tuple(row["window"]))
                landed_lp, landed_gsp = arrivals.get(stamp, (0, Fraction()))
                if entry["kind"] == "naval_cargo" and row["operation"] == "load" and (
                        lp - landed_lp < cargo["lp_thirds"] or gsp - landed_gsp < to_fraction(cargo["gsp"])):
                    raise ValueError("Load only LP or GSP present at the departure port at the start of the naval segment.")
                if row["operation"] == "unload":
                    arrivals[stamp] = landed_lp + cargo["lp_thirds"], landed_gsp + to_fraction(cargo["gsp"])
                sign = -1 if row["operation"] == "load" else 1
                balance = lp + sign * cargo["lp_thirds"], gsp + sign * to_fraction(cargo["gsp"])
                if min(balance) < 0:
                    raise ValueError("The departure stockpile has insufficient LP or GSP for this load.")
                stock[key] = balance
        if entry["kind"] == "air_supply" and entry["payload"]["resource"] == "gsp":
            row = entry["payload"]
            origin, destination = ((row["side"], row["nation"], tuple(row[field])) for field in ("origin", "destination"))
            lp, gsp = stock.get(origin, (0, Fraction(0)))
            sent, delivered = (to_fraction(row[field]) for field in ("amount", "delivered"))
            if gsp < sent:
                raise ValueError("The airbase has insufficient GSP stock for this flight.")
            stock[origin] = lp, gsp - sent
            dest_lp, dest_gsp = stock.get(destination, (0, Fraction(0)))
            stock[destination] = dest_lp, dest_gsp + delivered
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


def air_supply_available(entries, side, nation, service, site, window, resource):
    """Review turn-start stock and qualifying rail arrivals, net of subsequent withdrawals."""
    from .water_transport import RAIL_FERRIES

    tracked = ("supply_logistics", "water_cargo", "air_supply", "infantry_air_stock", "naval_cargo", "river_cargo", "coastal_supply")
    older, current = [], []
    for entry in entries:
        if entry["kind"] in tracked:
            row = entry["payload"]
            if entry["kind"] == "coastal_supply" and row["operation"] != "gsp":
                continue
            turn = row["player_turn"] if "player_turn" in row else row["window"][:2]
            (current if turn == window else older).append(entry)
    if resource == "infantry":
        count = infantry_air_stock(older).get((side, nation, service, site), 0)
    else:
        count = supply_balances(older).get((side, nation, site), (0, 0))[1]
    for entry in current:
        kind, row = entry["kind"], entry["payload"]
        if kind in ("naval_cargo", "river_cargo"):
            cargo = row["cargo"]
            if (resource == "gsp" and cargo.get("kind") == "stock" and cargo["nation"] == nation and row["side"] == side
                    and tuple(row["site"]) == site and row["operation"] == "load"):
                count -= to_fraction(cargo["gsp"])
            continue
        if row["side"] != side or row["nation"] != nation:
            continue
        if kind == "supply_logistics" and resource == "gsp" and tuple(row["hex_key"]) == site:
            delta = logistics_delta(row)[1]
            count += delta if row.get("air_qualification") else min(0, delta)
        elif kind == "coastal_supply" and resource == "gsp" and tuple(row["site"]) == site:
            count -= 1
        elif kind == "water_cargo" and resource == "gsp":
            if tuple(row["origin"]) == site:
                count -= to_fraction(row["gsp"])
            if tuple(row["destination"]) == site and row["kind"] in RAIL_FERRIES:
                count += to_fraction(row["gsp"])
        elif kind == "air_supply" and row["resource"] == resource and tuple(row["origin"]) == site:
            if resource == "gsp" or row["service"] == service:
                count -= to_fraction(row["amount"])
        elif kind == "infantry_air_stock" and resource == "infantry" and row["service"] == service and tuple(row["site"]) == site:
            count += to_fraction(row["amount"]) * (1 if row["operation"] == "stage" else -1)
    return max(0, count)


def infantry_air_stock(entries):
    stock = {}
    for entry in entries:
        kind, row = entry["kind"], entry.get("payload", {})
        if kind != "infantry_air_stock" and (kind != "air_supply" or row["resource"] != "infantry"):
            continue
        identity = row["side"], row["nation"], row["service"]
        amount = to_fraction(row["amount"])
        if kind == "infantry_air_stock":
            site = (*identity, tuple(row["site"]))
            stock[site] = stock.get(site, 0) + amount * (1 if row["operation"] == "stage" else -1)
        else:
            site = (*identity, tuple(row["origin"]))
            destination = (*identity, tuple(row["destination"]))
            stock[site] = stock.get(site, 0) - amount
            stock[destination] = stock.get(destination, 0) + to_fraction(row["delivered"])
        if stock[site] < 0:
            raise ValueError("That airbase has insufficient staged Infantry SRPs.")
    return stock
