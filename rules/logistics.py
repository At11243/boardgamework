"""Exact location-based Continental LP and GSP accounting (R16a 15.S–T)."""

from fractions import Fraction

from .distribution import DistributionLedger, ProfiledQuartermasterLift, front_command_state
from .arctic_sorties import ARCTIC_TURNAROUND, turnaround_debit
from .foundations import to_fraction
from .national_politics import campaign_month, swedish_transit_charge
from .resources import RESOURCE_EVENT, ResourceLedger, scenario_lp_issue
from .soviet_rail import SOVIET_FACTORY_COMMISSION
from .supply_profiles import SUPPLY_AQM, SUPPLY_FUND, SUPPLY_USE
from .terminal_supply import TERMINAL_REPLACEMENT


def italian_ob_lp_thirds(turn):
    """Show the listed standard allotment for a confirmed Italian receipt."""
    year, month, half = (turn[field] for field in ("year", "month", "half"))
    if (year, month) < (1941, 7):
        return 0
    # Minor Axis OB p19 lists June I 1943, while pp21–22 direct
    # all remaining ground forces to withdraw starting May I.
    if (year, month) >= (1943, 5):
        return None
    return sum(scenario_lp_issue("italy", year, month, half))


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
    if operation in ("hq_general", "hq_offensive"):
        return 0, Fraction(0)
    if operation in ("gsp_general", "gsp_offensive", "hq_gsp_general", "hq_gsp_offensive"):
        points = to_fraction(payload.get("gsp"))
        if points <= 0:
            raise ValueError("GSP spending requires positive stacking points.")
        return 0, -points
    raise ValueError("Unknown supply ledger operation.")


def supply_balances(entries, *, resource_ledger=False):
    """Replay a history prefix. A negative stock indicates an invalid transaction."""
    stock = {}
    resources = ResourceLedger(stock)
    arrivals = {}
    swedish_transit = {}
    army_allocations = {}
    distribution = DistributionLedger()
    profiled_lift = ProfiledQuartermasterLift(distribution.qm_load)
    for index, entry in enumerate(entries):
        resources.observe(entry)
        if entry["kind"] == TERMINAL_REPLACEMENT:
            row = entry["payload"]
            resources.change((row["side"], row["nation"], tuple(row["site"])), -3)
        if entry["kind"] == ARCTIC_TURNAROUND:
            row = entry["payload"]
            lp, gsp = turnaround_debit(row)
            resources.change((row["side"], row["nation"], tuple(row["site"])), -lp, -gsp)
        if entry["kind"] == RESOURCE_EVENT:
            if entry["payload"]["operation"] == "refine_oil":
                from rules.strategic_strike import validate_oil_allocation

                validate_oil_allocation(entries[:index], entry["payload"])
            resources.apply(entry["payload"])
        if entry["kind"] == "naval_refuel":
            resources.spend_port_fuel(entry["payload"])
        if entry["kind"] == "naval_port_service":
            row = entry["payload"]
            resources.port_service(row, entries=entries[:index] if "nrp_paid_turns" in row else ())
        if entry["kind"] == "soviet_naval_maintenance" and entry["payload"]["operation"] in ("start", "finish"):
            review = resources.naval_reviews.get(("allied", tuple(entry["payload"]["site"])))
            if review and not review["supplied"]:
                raise ValueError("Out-of-supply naval facilities cannot start or complete refits.")
        if entry["kind"] == "river_operation" and entry["payload"]["operation"] == "rebuild":
            row = entry["payload"]
            site = tuple(row["counter_changes"][0]["after"]["hex_key"])
            review = resources.naval_reviews.get((row["side"], site))
            if review and not review["supplied"]:
                raise ValueError("Deploy new-build river shipping only at a supplied shipyard.")
        if entry["kind"] == "reinforcement_arrival" and entry["payload"]["category"] == "Naval unit":
            row = entry["payload"]
            site = tuple(row["arrival_supply"]["prepared"]["hex_key"])
            review = resources.naval_reviews.get((row["side"], site))
            if review and not review["supplied"]:
                raise ValueError("Deploy new-build naval shipping only at a supplied shipyard.")
        if entry["kind"] == "naval_cargo":
            resources.naval_cargo(entry["payload"])
        if entry["kind"] == SUPPLY_AQM:
            profiled_lift.reserve(entry["payload"])
        if entry["kind"] in (SUPPLY_FUND, SUPPLY_USE):
            row = entry["payload"]
            key = row["side"], row["nation"], tuple(row["site"])
            lp, gsp = stock.get(key, (0, Fraction()))
            balance = (lp - 1, gsp) if entry["kind"] == SUPPLY_FUND else (lp, gsp - to_fraction(row["gsp"]))
            if min(balance) < 0:
                raise ValueError("The profiled supply source has insufficient LP or GSP stock.")
            stock[key] = balance
            if entry["kind"] == SUPPLY_USE:
                stamp = tuple(row["window"][:2])
                attacking = row["status"] == "Offensive"
                limits = {qm: to_fraction(limit) if limit is not None else None for qm, limit in row["qm_limits"].items()}
                allocations, short, limits, dedicated = profiled_lift.plan(
                    stamp, attacking, limits, row.get("qm_pools", ()), to_fraction(row["sp"]), row.get("air_qm_legs", {}))
                for qm, used in allocations.items():
                    if qm not in dedicated:
                        distribution.quartermaster(stamp, qm, row["unit_id"], used, limits[qm], offensive=attacking)
                    profiled_lift.note_use(stamp, attacking, qm, used, short, dedicated)
            if entry["kind"] == SUPPLY_USE and (chain := row.get("distribution")):
                lost = front_command_state(entries[:index], row["window"])[1] if row["status"] == "Offensive" else {}
                distribution.assign(tuple(row["window"][:2]), chain["source"], army=row.get("army_id"),
                                    corps=row.get("corps_id"), group=chain.get("army_group_id"), army_limit=1,
                                    offensive_army_limit=0 if chain["source"] in lost else None,
                                    offensive_corps_limit=2 if chain.get("terminal_moving") else 4,
                                    offensive=row["status"] == "Offensive",
                                    recipient=row["counter_changes"][0]["after"]["hex_key"])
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
                    landed = (0, to_fraction(cargo["gsp"]) + 7 * cargo["lp_thirds"]) if row.get("convert_lp") else (
                        0 if row.get("delay_lp") else cargo["lp_thirds"], to_fraction(cargo["gsp"]))
                    arrivals[stamp] = landed_lp + landed[0], landed_gsp + landed[1]
                    resources.land(key, cargo["lp_thirds"], to_fraction(cargo["gsp"]), row)
                else:
                    resources.change(key, -cargo["lp_thirds"], -to_fraction(cargo["gsp"]))
        if supply := air_stock_flight(entry):
            row = supply
            origin, destination = ((row["side"], row["nation"], tuple(row[field])) for field in ("origin", "destination"))
            sent, delivered = (to_fraction(row[field]) for field in ("amount", "delivered"))
            if row["resource"] == "lp":
                resources.change(origin, lp=-int(sent))
                resources.land(destination, int(delivered), 0, row)
            else:
                resources.change(origin, gsp=-sent)
                resources.change(destination, gsp=delivered)
        if entry["kind"] == "water_cargo":
            record = entry["payload"]
            sender = (record["side"], record["nation"], tuple(record["origin"]))
            recipient = (record["side"], record["nation"], tuple(record["destination"]))
            old_lp, old_gsp = stock.get(sender, (0, Fraction(0)))
            lp, gsp = record["lp_thirds"], to_fraction(record["gsp"])
            if old_lp < lp or old_gsp < gsp:
                raise ValueError("The departure port has insufficient LP or GSP.")
            stock[sender] = old_lp - lp, old_gsp - gsp
            resources.land(recipient, lp, gsp, record)
        if entry["kind"] == "supply_logistics":
            record = entry["payload"]
            key = supply_stock_key(record)
            if record["operation"] == "army_lp":
                window = tuple(record["player_turn"])
                army = window, record["army_id"]
                if army in army_allocations:
                    raise ValueError("That Army HQ already has an LP allocation this Player Turn.")
                if record.get("terminal_moving") and any(when == window and allocation[1] == record["terminal_id"]
                                                          for (when, _), allocation in army_allocations.items()):
                    raise ValueError("A moving Continental terminal can fund only one Army HQ this Player Turn.")
                army_allocations[army] = (key[:2], record["terminal_id"], record.get("army_group_id"),
                                          record.get("army_group_role"), record.get("qm_id"), record.get("qm_limit"))
            elif record["operation"] == "hq_offensive":
                window = tuple(record["player_turn"])
                army = window, record["army_id"]
                command = (record.get("army_group_id"), record.get("army_group_role"), record.get("qm_id"),
                           record.get("qm_limit"))
                if army_allocations.get(army) != (key[:2], record["terminal_id"], *command):
                    raise ValueError("That Army HQ needs a current LP allocation from this terminal.")
                if record.get("qm_id"):
                    limit = profiled_lift.ordinary_limit(window, record["qm_id"], record["qm_limit"])
                    distribution.quartermaster(window, record["qm_id"], record["counter_changes"][0]["unit_id"],
                                                to_fraction(record["qm_sp"]),
                                                to_fraction(limit) if limit is not None else None, offensive=True)
            if record["operation"] in ("army_lp", "hq_offensive"):
                received = (record["counter_changes"][0]["after"]["hex_key"]
                            if record["operation"] == "hq_offensive" else None)
                distribution.assign(tuple(record["player_turn"]), record["terminal_id"], army=record["army_id"],
                                    corps=record.get("corps_id"), group=record.get("army_group_id"),
                                    army_limit=4 if record.get("army_group_role") == "rear_bonus" else 3,
                                    offensive_army_limit=(1 if record.get("terminal_moving")
                                                          else (2 if record.get("army_group_role") == "rear_bonus" else 1)
                                                          if record.get("front_hq_lost") else None),
                                    offensive=record["operation"] == "hq_offensive", recipient=received)
            elif record["operation"] == "hq_general":
                distribution.assign(tuple(record["player_turn"]), record["terminal_id"] or key,
                                    army=record.get("army_id"), corps=record.get("corps_id"),
                                    group=record.get("army_group_id"),
                                    army_limit=4 if record.get("army_group_role") == "rear_bonus" else 3)
            elif record["operation"] in ("hq_gsp_general", "hq_gsp_offensive"):
                distribution.assign(tuple(record["player_turn"]), ("gsp", record["army_id"]), army=record["army_id"],
                                    corps=record.get("corps_id"), offensive=record["operation"] == "hq_gsp_offensive",
                                    recipient=record["counter_changes"][0]["after"]["hex_key"])
            before_lp, before_gsp = stock.get(key, (0, Fraction(0)))
            lp, gsp = logistics_delta(record)
            balance = before_lp + lp, before_gsp + gsp
            if min(balance) < 0:
                raise ValueError("The selected stockpile has insufficient LP or GSP.")
            stock[key] = balance
    return resources if resource_ledger else stock


def air_stock_flight(entry):
    row = entry.get("payload", {})
    if entry["kind"] == "air_supply" and row["resource"] in ("gsp", "lp"):
        return row
    if entry["kind"] == "airborne_drop" and (supply := row.get("tug_supply")):
        return {**supply, "destination": row["site"], "window": row["window"], "side": row["side"], "resource": "gsp"}
    return None


def air_supply_available(entries, side, nation, service, site, window, resource):
    """Review turn-start stock and qualifying rail arrivals, net of subsequent withdrawals."""
    from .water_transport import RAIL_FERRIES

    tracked = ("supply_logistics", RESOURCE_EVENT, SUPPLY_FUND, SUPPLY_USE, "water_cargo", "air_supply",
               "infantry_air_stock", "naval_cargo", "river_cargo", "coastal_supply", "airborne_drop", ARCTIC_TURNAROUND)
    current = []
    cutoff = len(entries)
    for index, entry in enumerate(entries):
        if entry["kind"] not in tracked:
            continue
        row = entry["payload"]
        if entry["kind"] == "airborne_drop" and not row.get("tug_supply"):
            continue
        if entry["kind"] == "coastal_supply" and row["operation"] != "gsp":
            continue
        turn = row.get("player_turn", row.get("window", ())[:2])
        if turn == window:
            cutoff = min(cutoff, index)
            current.append(entry)
    older = entries[:cutoff]
    slot = int(resource == "gsp")
    if resource == "infantry":
        count = infantry_air_stock(older).get((side, nation, service, site), 0)
    else:
        count = supply_balances(older).get((side, nation, site), (0, 0))[slot]
    for entry in current:
        kind, row = entry["kind"], entry["payload"]
        if kind == "airborne_drop":
            order = air_stock_flight(entry)
            if resource == "gsp" and order["side"] == side and order["nation"] == nation and tuple(order["origin"]) == site:
                count -= order["amount"]
            continue
        if kind in ("naval_cargo", "river_cargo"):
            cargo = row["cargo"]
            if (resource in ("gsp", "lp") and cargo.get("kind") == "stock" and cargo["nation"] == nation and row["side"] == side
                    and tuple(row["site"]) == site and row["operation"] == "load"):
                count -= to_fraction(cargo["gsp" if resource == "gsp" else "lp_thirds"])
            continue
        if row["side"] != side or row["nation"] != nation:
            continue
        if kind == ARCTIC_TURNAROUND and resource in ("gsp", "lp") and tuple(row["site"]) == site:
            count -= turnaround_debit(row)[slot]
        elif kind == "supply_logistics" and resource in ("gsp", "lp") and tuple(row["hex_key"]) == site:
            delta = logistics_delta(row)[slot]
            count += delta if row.get("air_qualification") else min(0, delta)
        elif kind == RESOURCE_EVENT and resource in ("gsp", "lp"):
            amount = to_fraction(row["gsp" if resource == "gsp" else "lp_thirds"])
            if row["operation"] in ("rail", "rqm"):
                if tuple(row["site"]) == site:
                    count -= amount
                destination = row["path"][-1] if row["operation"] == "rail" else row["destination"]
                if tuple(destination) == site and (resource == "gsp" or not row["delay_lp"]):
                    count += amount
            elif resource == "gsp" and row["operation"] in ("aid", "provision") and tuple(row["site"]) == site:
                count -= amount
            elif row["operation"] == "qm_load" and tuple(row["site"]) == site:
                count -= amount
            elif (row["operation"] == "qm_unload" and tuple(row["site"]) == site
                  and row["loaded_at"] != row["site"] and (resource == "gsp" or not row.get("delay_lp"))):
                count += amount
        elif kind == SUPPLY_FUND and resource == "lp" and tuple(row["site"]) == site:
            count -= 1
        elif kind == "coastal_supply" and resource == "gsp" and tuple(row["site"]) == site:
            count -= 1
        elif kind == SUPPLY_USE and resource == "gsp" and tuple(row["site"]) == site:
            count -= to_fraction(row["gsp"])
        elif kind == "water_cargo" and resource in ("gsp", "lp"):
            amount = to_fraction(row["gsp" if resource == "gsp" else "lp_thirds"])
            if tuple(row["origin"]) == site:
                count -= amount
            if tuple(row["destination"]) == site and row["kind"] in RAIL_FERRIES and (
                    resource == "gsp" or not row.get("delay_lp")):
                count += amount
        elif kind == "air_supply" and row["resource"] == resource and tuple(row["origin"]) == site:
            if resource != "infantry" or row["service"] == service:
                count -= to_fraction(row["amount"])
        elif kind == "infantry_air_stock" and resource == "infantry" and row["service"] == service and tuple(row["site"]) == site:
            count += to_fraction(row["amount"]) * (1 if row["operation"] == "stage" else -1)
    if resource in ("gsp", "lp"):
        count = min(count, supply_balances(entries).get((side, nation, site), (0, 0))[slot])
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
