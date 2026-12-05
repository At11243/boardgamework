"""Campaign resource transactions under R16a 15.S–W."""

from fractions import Fraction

from .dice import validate_roll
from .foundations import to_fraction
from .foreign_aid import FOREIGN_AID, aid_quantity, apply_aid


RESOURCE_EVENT = "resource_logistics"
INITIAL = ("initial_supply_and_events", "initial_administration")
RAIL_WINDOW = "movement_ground_and_air"
NAVAL_WINDOWS = ("movement_naval_segments", "pursuit_movement")
NAVAL_BASE_NSP = {"Small Port": 3, "General Port": 6, "Large Port": 6, "Great Port": 6}
LOWER_PORT = {"Great Port": "Large Port", "Large Port": "General Port", "General Port": "Small Port"}
ITALIAN_EXTRA_ISSUES = {(1942, 6, "I"), (1942, 8, "I"), (1942, 10, "I"), (1942, 12, "II"),
                        (1943, 2, "I"), (1943, 4, "I")}
CAPTURE_COMBAT = ("combat_advance", "combat_retreat", "combat_decisive", "combat_stavka",
                  "airborne_assault_result", "river_assault_result")


def ownership_changes(entry):
    kind = entry["kind"]
    if kind == "hex_ownership":
        return entry["payload"]
    if kind in (*CAPTURE_COMBAT, "ground_overrun", "stack_move", "ownership_ruling", "airborne_drop", "air_transport",
                "national_surrender", "romanian_defection", "finnish_armistice_decision", "finnish_defection_retreat", "river_cargo",
                "fortification_status"):
        return entry["payload"].get("ownership_changes", [])
    return entry.get("ownership_changes", []) if kind == "move" else []


def national_gsp_rate(nation, side, year):
    """Monthly National GSP Production table, C16 p15. None means unlisted."""
    index = year - 1941
    if not 0 <= index <= 2:
        raise ValueError("The National GSP Production chart covers 1941–1943.")
    rates = {"soviet union": (1, 2, 3), "germany": (5, 5, 5), "italy": (0, 0, 0), "finland": (2, 2, 2)}
    if nation in rates:
        return rates[nation][index]
    return (0, 1, 1)[index] if side == "axis" else None


def scenario_lp_issue(nation, year, month, half, *, odessa_axis=None):
    """Standard monthly issue and any separately dated extra, Minor Axis OB pp19, 38."""
    if nation == "slovakia" and (year, month) >= (1941, 6):
        return 1, 0
    if nation == "finland" and (year, month) >= (1941, 7):
        return 1, 0
    if nation == "bulgaria" and (year, month) >= (1941, 7):
        return 1, 0
    if nation in ("hungary", "romania"):
        when = year, month, half
        if nation == "romania" and (1941, 7, "I") <= when <= (1942, 5, "I"):
            if type(odessa_axis) is not bool:
                raise ValueError("Confirm whether Axis forces currently own Odessa (Minor Axis OB p23).")
            return (1 if odessa_axis else 2), 0
        if nation == "hungary" and (1941, 7) <= (year, month) <= (1941, 10):
            return 2, 0
        if nation == "hungary" and (1941, 11, "I") <= when <= (1942, 5, "I"):
            return 1, 0
        if (1942, 6, "I") <= when <= (1943, 1, "I") and half == "I":
            return (2 if month % 2 == 0 else 1), 0
        if year == 1943 and month in (2, 4, 6) and half == "I":
            return 1, 0
    if nation == "italy" and (1941, 7) <= (year, month) < (1943, 5):
        return 1, int((year, month, half) in ITALIAN_EXTRA_ISSUES)
    return 0, 0


def german_lp_issue(year, month, half, command):
    """Per-Game-Turn allotments in LP thirds (Axis OB v1.7, printed p6)."""
    when = year, month, half
    if (1941, 6, "II") <= when <= (1941, 10, "I"):
        return {"nord": 3, "mitte": 3, "sud": 3, "norwegen": 6}.get(command, 0)
    if command == "norwegen" and (1942, 5, "I") <= when <= (1942, 10, "I"):
        return 6
    if command in ("nord", "mitte", "sud"):
        if (1941, 10, "II") <= when <= (1942, 4, "II"):
            return 6
        if (1942, 5, "I") <= when <= (1943, 6, "II"):
            return 4
    return 0


def german_lp_pool(year, month, half, command):
    if (year, month, half) >= (1941, 10, "II") and command in ("nord", "mitte", "sud"):
        return "nord_mitte_sud"
    return command


def interrupted_port_turns(reviews, start, end):
    """Count a turn with a recorded supply cut as unavailable for facility work."""
    findings = {}
    for turn, supplied in reviews:
        findings.setdefault(turn, []).append(supplied)
    supplied = True
    interrupted = set()
    for turn in range(1, end):
        changes = findings.get(turn, [])
        if changes:
            supplied = changes[-1]
        if turn >= start and (not supplied or False in changes):
            interrupted.add(turn)
    return interrupted


def freight_sp(lp_thirds, gsp):
    whole, thirds = divmod(lp_thirds, 3)
    return 5 * whole + 2 * thirds + to_fraction(gsp) / 4


def air_lp_capacity(sp):
    """Largest number of LP thirds that fit the tripled rail/sea LP load."""
    whole, remaining = divmod(sp, 15)
    return 3 * whole + min(2, remaining // 6)


def captured_amount(lp_thirds, gsp, roll):
    if roll == 10:
        return lp_thirds, gsp
    return lp_thirds * roll // 10, gsp * roll // 10


def validate_port_delivery(row, cargo, *, unloading):
    if type(cargo.get("from_terminal", False)) is not bool or any(
            type(row.get(field, False)) is not bool for field in ("convert_lp", "delay_lp")):
        raise ValueError("Invalid LP arrival instructions.")
    if (row.get("convert_lp") or row.get("delay_lp")) and (not unloading or not cargo.get("lp_thirds")
            or row.get("convert_lp") and row.get("delay_lp")):
        raise ValueError("Conversion or delay applies to the landing of LP.")


def validate_capture_stamp(change):
    stamp = change.get("stock_capture")
    if stamp is None:
        return
    if (not isinstance(stamp, dict) or not isinstance(stamp.get("nation"), str) or not stamp["nation"].strip()
            or change["before"] not in ("axis", "allied") or change["after"] not in ("axis", "allied")
            or type(stamp.get("ready_turn")) is not int or stamp["ready_turn"] < 1):
        raise ValueError("A stock seizure needs a recorded capturing nation and availability turn.")
    if stamp.get("roll") is not None and validate_roll(stamp["roll"])["roll_type"] != "1D10":
        raise ValueError("Combat capture is resolved on 1D10.")


def provision_cost(service, loads):
    if service == "air":
        rates = {"F": 1, "A": 1, "D": 1, "R": 1, "B": 2, "HB": 2, "T": 2, "G": 0}
        if any(load.get("code") not in rates or to_fraction(load.get("wings")) not in (Fraction(1, 2), 1) for load in loads):
            raise ValueError("Review the printed air type and Wing or Squadron size (15.T.3.c and 15.U.2.a).")
        return sum(rates[load["code"]] * to_fraction(load["wings"]) for load in loads)
    rates = {"DD": Fraction(1, 6), "DE": Fraction(1, 6), "DEF": 1, "TBF": Fraction(1, 2)}
    if any(load.get("code") not in rates for load in loads):
        raise ValueError("This port can provision only Escorts, DEFs and TBFs with GSP (15.U.3).")
    return sum(rates[load["code"]] for load in loads)


def validate_resource_event(row, site_key):
    if (not isinstance(row, dict) or row.get("side") not in ("axis", "allied")
            or any(not isinstance(row.get(key), str) or not row[key].strip() for key in ("nation", "ruling"))):
        raise ValueError("Record the stockpile's owner and governing authority.")
    window, op = row.get("window"), row.get("operation")
    if (not isinstance(window, list) or len(window) != 3 or type(window[0]) is not int or window[0] < 1
            or type(window[1]) is not int or window[1] not in (0, 1) or not isinstance(window[2], str)):
        raise ValueError("Record the resource transaction's Player Turn.")
    row = {**row, "site": list(site_key(row.get("site")))}
    lp, gsp = row.get("lp_thirds"), to_fraction(row.get("gsp"))
    naval_review = op in ("fuel_receipt", "naval_supply_review")
    captured_fuel = to_fraction(row.get("fuel_points", 0)) if op == "capture" else 0
    if (type(lp) is not int or lp < 0 or gsp < 0
            or not (lp or gsp or captured_fuel) and op not in ("service_review", "refine_oil") and not naval_review):
        raise ValueError("Record positive LP thirds or GSP.")
    row["gsp"] = str(gsp)
    if op == "refine_oil":
        if (lp or gsp or window[2] not in INITIAL or any(not isinstance(row.get(field), str) or not row[field]
                for field in ("oilfield", "refinery")) or row["oilfield"] == row["refinery"]
                or any(type(row.get(field)) is not int or row[field] < 1 for field in ("field_category", "refinery_category"))
                or row.get("side_order") not in (["axis", "allied"], ["allied", "axis"])
                or row["side_order"][window[1]] != row["side"]):
            raise ValueError("Record a friendly oilfield, refinery, capacity and owning Initial Phase.")
        amount = to_fraction(row.get("oil_points"))
        if not 0 < amount <= min(row["field_category"], row["refinery_category"]) or to_fraction(row.get("fuel_points")) != amount * 200:
            raise ValueError("Each processed Oil Point produces 10 FPP or 200 Fuel Points (R16a 4.E.3).")
        row["oil_site"] = list(site_key(row.get("oil_site")))
    elif naval_review:
        if (lp or gsp or window[2] not in (*INITIAL, *NAVAL_WINDOWS)
                or row.get("port_type") not in NAVAL_BASE_NSP):
            raise ValueError("Record the naval stock or supply review at a rated port.")
        if op == "fuel_receipt":
            if type(row.get("fuel_points")) is not int or row["fuel_points"] < 1 or window[2] not in INITIAL:
                raise ValueError("Record a positive externally authorized Fuel Point receipt during Initial Supply.")
        elif type(row.get("supplied")) is not bool or type(row.get("facility")) is not bool:
            raise ValueError("Record the port's supply finding and whether a naval facility is present.")
        elif row.get("system") not in (None, "continental", "overseas"):
            raise ValueError("Record the port's Continental or Overseas supply system.")
        elif "source" in row:
            if row.get("system") != "overseas" or not row["supplied"]:
                raise ValueError("An active supplying terminal belongs to an in-supply Overseas port.")
            row["source"] = list(site_key(row["source"]))
        if "rail_path" in row or "rail_network" in row:
            path, network = row.get("rail_path"), row.get("rail_network")
            if (op != "naval_supply_review" or "source" not in row or not isinstance(path, list)
                    or len(path) < 2 or not isinstance(network, str) or not network):
                raise ValueError("A naval RSR review needs its terminal, rail path and committed network.")
            row["rail_path"] = [list(site_key(key)) for key in path]
            if row["rail_path"][0] != row["source"] or row["rail_path"][-1] != row["site"]:
                raise ValueError("The naval RSR must connect its supplying terminal to the reviewed port.")
        if "mixed_qm_legs" in row or "qm_hq" in row:
            from rules.supply_profiles import validate_mixed_service_qm_route

            if op != "naval_supply_review" or "source" not in row:
                raise ValueError("Mixed QMs supply a naval port from its reviewed terminal.")
            row["mixed_qm_legs"] = validate_mixed_service_qm_route(row, row["source"], row["site"], site_key)
        elif "rvsr_edges" in row:
            edges, qm = row["rvsr_edges"], row.get("qm_id")
            if (op != "naval_supply_review" or "source" not in row or "rail_path" in row or "qmsr_path" in row
                    or "qm_chain" in row or not isinstance(qm, str) or not qm
                    or not isinstance(edges, list) or not 1 <= len(edges) <= 120
                    or any(not isinstance(edge, list) or len(edge) != 2 for edge in edges)):
                raise ValueError("A naval RvSR review needs its terminal, River Quartermaster and river hexsides.")
            edges = [[list(site_key(a)), list(site_key(b))] for a, b in edges]
            if (row["source"] not in edges[0] or row["site"] not in edges[-1]
                    or any(not any(bank in end for bank in start) for start, end in zip(edges, edges[1:]))):
                raise ValueError("The naval RvSR must connect its supplying terminal to the reviewed port.")
            row["rvsr_edges"] = edges
        elif "qmsr_path" in row or "qm_id" in row or "qm_chain" in row:
            path, qm = row.get("qmsr_path"), row.get("qm_id")
            if (op != "naval_supply_review" or "source" not in row or "rail_path" in row
                    or not isinstance(path, list) or len(path) < 2 or not isinstance(qm, str) or not qm):
                raise ValueError("A naval QMSR review needs its terminal, Quartermaster and route.")
            row["qmsr_path"] = [list(site_key(key)) for key in path]
            if row["qmsr_path"][0] != row["source"] or row["qmsr_path"][-1] != row["site"]:
                raise ValueError("The naval QMSR must connect its supplying terminal to the reviewed port.")
            if "qm_chain" in row:
                chain = row["qm_chain"]
                if (not isinstance(chain, list) or not chain or chain[0] != qm
                        or any(not isinstance(uid, str) or not uid for uid in chain) or len(set(chain)) != len(chain)):
                    raise ValueError("Record the distinct Quartermasters in order from the supplying terminal.")
    elif op == "rail":
        from .rail import GAUGES
        from .rail_capacity import CHART_NETWORKS, charged_networks, compact_networks, valid_network

        raw_path, networks = row.get("path"), row.get("capacity_networks")
        if (window[2] != RAIL_WINDOW or not isinstance(raw_path, list) or len(raw_path) < 2
                or not isinstance(networks, list) or len(networks) != len(raw_path)
                or not all(valid_network(network) and (
                    network not in CHART_NETWORKS or CHART_NETWORKS[network][2] == row.get("gauge")) for network in networks)
                or row.get("capacity_charges") != (charged_networks(compact_networks(networks))
                                                   if to_fraction(row.get("capacity_sp")) else [])
                or row.get("gauge") not in GAUGES or not isinstance(row.get("capacity_nation"), str)
                or type(row.get("rail_lp_exempt", False)) is not bool
                or row.get("rail_lp_exempt") and (row["nation"] != "italy" or not lp)
                or to_fraction(row.get("capacity_sp")) != freight_sp(0 if row.get("rail_lp_exempt") else lp, gsp)
                or type(row.get("delay_lp")) is not bool or row["delay_lp"] and not lp):
            raise ValueError("Rail freight needs a reviewed route, exact load and railway charges.")
        row["path"] = [list(site_key(site)) for site in raw_path]
        if row["path"][0] != row["site"] or len({tuple(site) for site in row["path"]}) != len(row["path"]):
            raise ValueError("Freight must leave the named stockpile and follow a continuous route.")
    elif op == "rqm":
        destination = list(site_key(row.get("destination")))
        route, capacity = row.get("river_path"), to_fraction(row.get("rqm_capacity"))
        if (window[2] != RAIL_WINDOW or destination == row["site"] or not isinstance(route, list)
                or len(route) > 120 or not isinstance(row.get("carrier"), str) or not row["carrier"]
                or type(row.get("delay_lp")) is not bool or capacity <= 0 or freight_sp(lp, gsp) > capacity):
            raise ValueError("Record an emplaced River QM, usable 120-hexside route and an in-capacity freight load.")
        if any(not isinstance(edge, (tuple, list)) or len(edge) != 2 for edge in route):
            raise ValueError("The River QM needs confirmed navigable hexsides.")
        validate_port_delivery(row, row, unloading=True)
        row["river_path"] = [[list(site_key(site)) for site in edge] for edge in route]
        legs = [(row["site"], destination, row["river_path"])]
        if "water_path" in row:
            water, split = row["water_path"], row.get("river_before")
            if not isinstance(water, list) or not 1 <= len(water) <= 7 or type(split) is not int or not 0 <= split <= len(route):
                raise ValueError("Record one reviewed non-river stretch and its adjoining river legs.")
            water = [list(site_key(site)) for site in water]
            if len(set(map(tuple, water))) != len(water):
                raise ValueError("Do not revisit a hex in the non-river stretch.")
            row["water_path"] = water
            legs = [(row["site"], water[0], row["river_path"][:split]),
                    (water[-1], destination, row["river_path"][split:])]
        if any((start != end if not leg else start not in leg[0] or end not in leg[-1] or
                any(not any(site in b for site in a) for a, b in zip(leg, leg[1:]))) for start, end, leg in legs):
            raise ValueError("The RQM's confirmed river route must connect the stockpile ports.")
        row["destination"] = destination
    elif op in ("produce", "allowance"):
        month = row.get("month")
        if (window[2] not in INITIAL or not isinstance(month, list) or len(month) != 2
                or type(month[0]) is not int or not 1941 <= month[0] <= 1943
                or type(month[1]) is not int or not 1 <= month[1] <= 12):
            raise ValueError("Record the production month in Initial Supply or Administration.")
        if op == "produce":
            ids = row.get("isolated_units")
            if (lp or not isinstance(ids, list) or not ids or any(not isinstance(uid, str) or not uid for uid in ids)
                    or len(set(ids)) != len(ids)):
                raise ValueError("Identify the eligible isolated Overseas counters.")
            rate = national_gsp_rate(row["nation"], row["side"], month[0])
            if not 0 < gsp <= (len(ids) if rate is None else rate):
                raise ValueError("The receipt exceeds the eligible National GSP production.")
        else:
            half = row.get("issue")
            if gsp or row["side"] != "axis" or half not in ("I", "II"):
                raise ValueError("Choose a supported dated Barbarossa LP allowance.")
            if row["nation"] == "bulgaria" and row.get("active_operations") is not True:
                raise ValueError("The Bulgarian issue requires active combat operations (Minor Axis OB p3).")
            limit = (german_lp_issue(*month, half, row.get("command", "")) if row["nation"] == "germany"
                     else sum(scenario_lp_issue(row["nation"], *month, half, odessa_axis=row.get("odessa_axis"))))
            if lp > limit:
                raise ValueError("The selected date and command have insufficient published LP allowance.")
    elif op == "capture":
        provenance, roll = row.get("source_action"), row.get("roll")
        if (window[2] not in INITIAL or not isinstance(provenance, str) or not provenance or captured_fuel < 0
                or type(row.get("combat")) is not bool
                or row["combat"] != (roll is not None)):
            raise ValueError("Record the qualifying ownership action and the required combat capture die.")
        if roll is not None:
            row["roll"] = validate_roll(roll)
            if row["roll"]["roll_type"] != "1D10":
                raise ValueError("Combat stockpile capture uses 1D10.")
    elif op == "aid":
        if (window[2] not in INITIAL or lp or row["side"] != "allied"
                or row.get("authority") not in ("free_allied", "lend_lease")
                or not isinstance(row.get("recipient"), str) or row["recipient"] == row["nation"]
                or not row["recipient"].strip()):
            raise ValueError("Only an authorized Allied Free Allied or Lend Lease recipient can receive GSP.")
    elif op in ("provision", "service_review"):
        service = row.get("service")
        windows = INITIAL if service == "air" else (*INITIAL, *NAVAL_WINDOWS)
        if lp or window[2] not in windows or service not in ("air", "naval"):
            raise ValueError("Commit GSP for eligible air or naval provision in the Initial Phase.")
        if op == "provision":
            ids, loads = row.get("units"), row.get("service_loads")
            if (not isinstance(ids, list) or not ids or any(not isinstance(uid, str) or not uid for uid in ids)
                    or len(set(ids)) != len(ids) or not isinstance(loads, list) or len(loads) != len(ids)
                    or not all(isinstance(load, dict) for load in loads) or provision_cost(service, loads) != gsp):
                raise ValueError("Select distinct eligible units and charge the correct GSP for provisions.")
        elif gsp or type(row.get("isolated")) is not bool:
            raise ValueError("Record whether the airbase or naval port is isolated.")
    elif op in ("qm_load", "qm_unload"):
        kind = row.get("capacity_class")
        lp_limit, gsp_limit = {"standard": (6, 40), "small": (1, 20), "large": (3, 30)}.get(kind, (0, 0))
        if (window[2] != RAIL_WINDOW or not isinstance(row.get("carrier"), str) or not row["carrier"]
                or kind not in ("standard", "small", "large") or lp and gsp
                or lp > lp_limit or gsp > gsp_limit or type(row.get("from_terminal")) is not bool
                or type(row.get("delay_lp", False)) is not bool or op == "qm_load" and row.get("delay_lp")):
            raise ValueError("Quartermaster freight needs a Tactical move, one commodity and the printed carrying capacity.")
        if op == "qm_unload":
            row["loaded_at"] = list(site_key(row.get("loaded_at")))
    else:
        raise ValueError("Unknown resource ledger operation.")
    return row


class ResourceLedger:
    """Apply new transactions to the existing stock ledger, including held LP."""

    def __init__(self, stock):
        self.stock = stock
        self.holds = {}
        self.captured = {}
        self.claims = {}
        self.provisions = set()
        self.service_reviews = {}
        self.qm_cargo = {}
        self.fuel = {}
        self.fuel_held = {}
        self.fuel_landed = {}
        self.aid_deliveries, self.aid_references = {}, set()
        self.naval_reviews = {}
        self.naval_review_timeline = {}
        self.base_stores = {}
        self.base_munitioning = {}
        self.base_fueling = {}
        self.port_outages = {}
        self.continental_munitioning = {}
        self.naval_sources = {}
        self.naval_funding = {}
        self.ownership = {}
        self.resolved_captures = set()
        self.lp_captures = {}
        self.lp_destructions = {}

    def observe(self, entry):
        for change in ownership_changes(entry):
            site = tuple(change["key"])
            self.ownership[site] = (entry.get("action_id"), entry["kind"], change)
            if change["before"] != change["after"]:
                self.naval_sources = {key: profile for key, profile in self.naval_sources.items()
                                      if key[2] != site or key[0] == change["after"]}
                self.naval_reviews = {key: review for key, review in self.naval_reviews.items() if key[1] != site}
                self.base_stores = {key: amount for key, amount in self.base_stores.items() if key[1] != site}
                self.port_outages = {key: turn for key, turn in self.port_outages.items() if key[1] != site}
                self.continental_munitioning = {key: turn for key, turn in self.continental_munitioning.items() if key[1] != site}
            if stamp := change.get("stock_capture"):
                side = change["after"]
                stock = self.enemy_stock(side, site)
                quantity = sum(q[0] for q in stock.values()), sum(q[1] for q in stock.values())
                if any(quantity):
                    self.capture((side, stamp["nation"], site), *quantity,
                                 stamp["roll"]["value"] if stamp.get("roll") else 10, ready_turn=stamp["ready_turn"])
                    self.resolved_captures.add((entry.get("action_id"), site))
                    if quantity[0]:
                        self.lp_captures[entry["action_id"], side, site] = quantity[0]
                if self.enemy_fuel(side, site):
                    self.resolved_captures.add((entry.get("action_id"), site))
                self.capture_fuel(side, stamp["nation"], site, stamp["roll"]["value"] if stamp.get("roll") else 10,
                                  stamp["ready_turn"])
        payload = entry.get("payload")
        from .supply_profiles import SUPPLY_FUND, SUPPLY_PROFILE

        if entry["kind"] == FOREIGN_AID:
            aid = apply_aid(self.aid_deliveries, self.aid_references, entry)
            if aid["branch"] == "fuel":
                amount, _ = aid_quantity(aid)
                if payload["operation"] == "deliver":
                    key = aid["side"], aid["donor_nation"], tuple(aid["origin_site"])
                    if self.fuel.get(key, 0) < amount:
                        raise ValueError("The donor stockpile has insufficient Fuel Points for this aid.")
                    self.fuel[key] -= amount
                elif payload["operation"] == "release":
                    key = aid["side"], aid["recipient_nation"], tuple(aid["site"])
                    self.fuel[key] = self.fuel.get(key, 0) + amount
        if entry["kind"] == SUPPLY_PROFILE:
            self.naval_sources[payload["side"], payload["nation"], tuple(payload["site"])] = entry.get("action_id")
        if entry["kind"] == SUPPLY_FUND and payload["purpose"] == "naval":
            key = payload["side"], payload["nation"], tuple(payload["site"])
            self.naval_funding[key, tuple(payload["window"][:2])] = payload["profile_id"]
        if entry["kind"] == "port_shipping" and (recovery := payload.get("cargo_recovery")):
            side, site = payload["side"], tuple(payload["site"])
            stamp = recovery["ready_turn"], (side, recovery["nation"], site)
            lp, gsp, fuel = recovery["lp_thirds"], to_fraction(recovery["gsp"]), to_fraction(recovery["fuel_points"])
            previous_lp, previous_gsp = self.captured.get(stamp, (0, 0))
            if lp or gsp:
                self.captured[stamp] = previous_lp + lp, previous_gsp + gsp
            if fuel:
                self.fuel_held[stamp] = self.fuel_held.get(stamp, 0) + fuel
            if lp:
                self.lp_captures[entry["action_id"], side, site] = lp
        if self.qm_cargo:
            changes = (payload.get("counter_changes", ()) if isinstance(payload, dict) else ())
            quartermasters = (payload.get("quartermaster_losses", ()) if entry["kind"] == "stack_move"
                             else entry.get("quartermaster_losses", ()))
            for change in changes:
                if change.get("before") and change.get("after") is None:
                    self.qm_cargo.pop(change["unit_id"], None)
            for change in quartermasters:
                cargo = self.qm_cargo.pop(change["unit_id"], None)
                if cargo and cargo["lp_thirds"]:
                    credited_side = "allied" if cargo["side"] == "axis" else "axis"
                    key = entry["action_id"], credited_side
                    self.lp_destructions[key] = self.lp_destructions.get(key, 0) + cargo["lp_thirds"]
        if entry["kind"] == "turn_advance" and isinstance(payload, dict):
            after = payload["after_turn"]
            self.release(after["game_turn"], after["side_order"][after["player_turn_index"]])

    def release(self, turn, side):
        for item, amount in list(self.fuel_held.items()):
            due, key = item
            if due <= turn and side == key[0]:
                self.fuel[key] = self.fuel.get(key, 0) + amount
                del self.fuel_held[item]
        for item, amount in list(self.holds.items()):
            due, key = item
            if due <= turn and key[0] == side:
                self.change(key, amount)
                del self.holds[item]
        for item, amount in list(self.captured.items()):
            due, key = item
            if due <= turn and key[0] == side:
                self.change(key, *amount)
                del self.captured[item]

    def land(self, key, lp, gsp, row):
        if lp and row.get("convert_lp") is True:
            gsp += 7 * lp
            lp = 0
        if lp and row.get("delay_lp") is True:
            item = row["window"][0] + 1, key
            self.holds[item] = self.holds.get(item, 0) + lp
            lp = 0
        self.change(key, lp, gsp)

    def change(self, key, lp=0, gsp=0):
        before = self.stock.get(key, (0, Fraction()))
        result = before[0] + lp, before[1] + gsp
        if min(result) < 0:
            raise ValueError("The departure stockpile has insufficient available LP or GSP.")
        self.stock[key] = result

    def enemy_stock(self, side, site):
        stock = {key: value for key, value in self.stock.items() if key[0] != side and key[2] == site and any(value)}
        for (_, key), amount in self.holds.items():
            if key[0] != side and key[2] == site:
                lp, gsp = stock.get(key, (0, 0))
                stock[key] = lp + amount, gsp
        for (_, key), amount in self.captured.items():
            if key[0] != side and key[2] == site:
                lp, gsp = stock.get(key, (0, 0))
                stock[key] = lp + amount[0], gsp + amount[1]
        return stock

    def apply(self, row):
        side, nation, site = row["side"], row["nation"], tuple(row["site"])
        lp, gsp, op = row["lp_thirds"], to_fraction(row["gsp"]), row["operation"]
        key = side, nation, site
        if op in ("fuel_receipt", "refine_oil"):
            self.fuel[key] = self.fuel.get(key, 0) + to_fraction(row["fuel_points"])
        elif op == "naval_supply_review":
            port = side, site
            self.naval_reviews[port] = row
            self.naval_review_timeline.setdefault(port, []).append((row["window"][0], row["supplied"]))
            if not row["supplied"] and row.get("system") == "continental":
                self.port_outages.setdefault(port, row["window"][0])
            elif row["supplied"]:
                self.port_outages.pop(port, None)
                self.continental_munitioning.pop(port, None)
        elif op == "rail":
            self.change(key, -lp, -gsp)
            self.land((side, nation, tuple(row["path"][-1])), lp, gsp, row)
        elif op == "rqm":
            stamp = op, row["carrier"], tuple(row["window"][:2])
            freight = self.claims.get(stamp, 0) + freight_sp(lp, gsp)
            if freight > to_fraction(row["rqm_capacity"]):
                raise ValueError("This River QM has no remaining freight capacity in the Player Turn.")
            self.change(key, -lp, -gsp)
            self.land((side, nation, tuple(row["destination"])), lp, gsp, row)
            self.claims[stamp] = freight
        elif op == "allowance":
            month = tuple(row["month"])
            if nation == "germany":
                pool = german_lp_pool(*month, row["issue"], row["command"])
                stamp = op, nation, month, row["issue"], pool
                total = self.claims.get(stamp, 0) + lp
                if total > german_lp_issue(*month, row["issue"], row["command"]):
                    raise ValueError("The selected German LP pool has insufficient allowance remaining this Game Turn.")
                self.claims[stamp] = total
                self.change(key, lp)
                return
            base, extra = scenario_lp_issue(nation, *month, row["issue"], odessa_axis=row.get("odessa_axis"))
            ordinary = op, nation, month
            additional = (*ordinary, row["issue"])
            base_left = max(0, base - self.claims.get(ordinary, 0))
            extra_left = max(0, extra - self.claims.get(additional, 0))
            if lp > base_left + extra_left:
                raise ValueError("This month's scenario LP allowance has already been drawn.")
            from_base = min(lp, base_left)
            self.claims[ordinary] = self.claims.get(ordinary, 0) + from_base
            self.claims[additional] = self.claims.get(additional, 0) + lp - from_base
            self.change(key, lp)
        elif op == "produce":
            month = tuple(row["month"])
            rate = national_gsp_rate(nation, side, month[0]) if op == "produce" else None
            if op == "produce" and rate is None:
                stamps = {(op, nation, uid): 1 for uid in row["isolated_units"]}
            else:
                stamp = op, nation, month
                stamps = {stamp: self.claims.get(stamp, 0) + (gsp if op == "produce" else lp)}
            if op == "produce" and rate is None and self.claims.keys() & stamps.keys():
                raise ValueError("One-off Overseas GSP have already been issued for a selected regiment.")
            if rate is not None and next(iter(stamps.values())) > rate:
                raise ValueError("This month's National GSP allowance has already been drawn.")
            self.claims.update(stamps)
            self.change(key, lp, gsp)
        elif op == "capture":
            source = self.ownership.get(site)
            stamp = row["source_action"], site
            if stamp in self.resolved_captures:
                raise ValueError("The stockpile from that ownership action has already been resolved.")
            if (source is None or source[0] != row["source_action"] or source[2].get("after") != side
                    or source[2].get("before") not in ("axis", "allied") or source[2]["before"] == side
                    or row["combat"] != (source[1] in CAPTURE_COMBAT)):
                raise ValueError("Capture requires the latest qualifying change of enemy ownership.")
            roll = row["roll"]["value"] if row["roll"] else 10
            fuel = self.enemy_fuel(side, site)
            if fuel != to_fraction(row.get("fuel_points", 0)):
                raise ValueError("Record all the remaining enemy Fuel Points in the capture.")
            if lp or gsp:
                self.capture(key, lp, gsp, roll)
                if lp:
                    self.lp_captures[row["source_action"], side, site] = lp
            self.capture_fuel(side, nation, site, roll, None)
            self.resolved_captures.add(stamp)
        elif op == "aid":
            self.change(key, gsp=-gsp)
            self.change((side, row["recipient"], site), gsp=gsp)
        elif op == "provision":
            when = tuple(row["window"][:2])
            stamps = {(row["service"], when, uid) for uid in row["units"]}
            if self.provisions & stamps:
                raise ValueError("A selected unit has already received these provisions this Player Turn.")
            self.change(key, gsp=-gsp)
            self.provisions.update(stamps)
            self.service_reviews[(row["service"], when, side, site)] = True
        elif op == "service_review":
            self.service_reviews[(row["service"], tuple(row["window"][:2]), side, site)] = row["isolated"]
        elif op == "qm_load":
            if row["carrier"] in self.qm_cargo:
                raise ValueError("Unload this Quartermaster's previous consignment first.")
            self.change(key, -lp, -gsp)
            self.qm_cargo[row["carrier"]] = row
        elif op == "qm_unload":
            cargo = self.qm_cargo.get(row["carrier"])
            fields = ("nation", "side", "carrier", "lp_thirds", "gsp", "capacity_class", "from_terminal")
            if not cargo or cargo["site"] != row["loaded_at"] or any(cargo[field] != row[field] for field in fields):
                raise ValueError("Unloading must match the cargo carried by this Quartermaster.")
            self.land(key, lp, gsp, row)
            del self.qm_cargo[row["carrier"]]

    def enemy_fuel(self, side, site):
        return sum(amount for (owner, _, key), amount in self.fuel.items() if owner != side and key == site) + sum(
            amount for (_, (owner, _, key)), amount in self.fuel_held.items() if owner != side and key == site)

    def capture_fuel(self, side, nation, site, roll, ready_turn):
        total = 0
        for key in list(self.fuel):
            if key[0] != side and key[2] == site:
                total += self.fuel.pop(key)
        for stamp in list(self.fuel_held):
            _, key = stamp
            if key[0] != side and key[2] == site:
                total += self.fuel_held.pop(stamp)
        if total:
            key = side, nation, site
            taken = total if roll == 10 else total * roll // 10
            if ready_turn is None:
                self.fuel[key] = self.fuel.get(key, 0) + taken
            elif taken:
                stamp = ready_turn, key
                self.fuel_held[stamp] = self.fuel_held.get(stamp, 0) + taken

    def naval_cargo(self, row):
        cargo = row["cargo"]
        site, side = tuple(row["site"]), row["side"]
        if cargo["kind"] == "fuel":
            key = side, cargo["nation"], site
            stamp = key, tuple(row["window"])
            landed = self.fuel_landed.get(stamp, 0)
            available, points = self.fuel.get(key, 0), to_fraction(cargo["fuel_points"])
            if row["operation"] == "load":
                if available - landed < points:
                    raise ValueError("Load only Fuel Points available at the start of this naval segment.")
                self.fuel[key] = available - points
            else:
                self.fuel[key] = available + points
                self.fuel_landed[stamp] = landed + points
        elif cargo["kind"] == "base_stores":
            review = self.naval_reviews.get((side, site))
            if row["operation"] == "load":
                if not review or not review["supplied"]:
                    raise ValueError("Record the stores' departure port as unisolated and in General Supply.")
            else:
                if not review or review["supplied"] or not review["facility"] or cargo["origin"] == list(site):
                    raise ValueError("Dedicated stores must arrive at a different out-of-supply naval facility.")
                stamp = side, site, tuple(row["month"])
                self.base_stores[stamp] = self.base_stores.get(stamp, 0) + cargo["nsp"]

    def spend_port_fuel(self, row):
        if row["operation"] != "start":
            return
        site, side = tuple(row["site"]), row["side"]
        nation = row.get("fuel_nation")
        review = self.naval_reviews.get((side, site))
        small_nsp = row.get("small_nsp")
        expected = None if small_nsp else self.fuel_restriction(
            side, site, row["after_group"]["refueling"]["segment"] // 4 + 1,
            from_stock=bool(nation), window=row["window"], phasing=row.get("phasing_side"),
        )
        if row.get("fuel_restriction") != expected:
            raise ValueError("The refueling booking must match the port's recorded supply restriction.")
        if review and not review["supplied"] and not nation and not small_nsp:
            if not expected or not expected.get("grace_port"):
                raise ValueError("Refuel at this out-of-supply port from delivered Fuel Point stock.")
            from .opening_setup import PORT_BASING_CAPACITY

            work = row["after_group"]["refueling"]
            stamp = site, work["segment"]
            total = self.base_fueling.get(stamp, 0) + len(row["before_group"]["members"])
            if total > PORT_BASING_CAPACITY[expected["grace_port"]]:
                raise ValueError("The reduced port's ship fueling capacity for this naval segment is committed.")
            self.base_fueling[stamp] = total
        if nation:
            key = side, nation, site
            points = to_fraction(row["after_group"]["refueling"]["points"])
            if points > self.fuel.get(key, 0):
                raise ValueError("This port has insufficient available Fuel Points for refueling.")
            self.fuel[key] -= points

    def overseas_naval_funded(self, review, window, phasing):
        if "source" not in review:
            return False
        turn, player = window[:2]
        if phasing and phasing != review["side"]:
            turn, player = (turn, 0) if player else (turn - 1, 1)
        key = review["side"], review["nation"], tuple(review["source"])
        profile = self.naval_sources.get(key)
        return profile is not None and self.naval_funding.get((key, (turn, player))) == profile

    def fuel_restriction(self, side, site, turn, *, from_stock=False, window=None, phasing=None):
        review = self.naval_reviews.get((side, site))
        if review and review["supplied"] and review["facility"] and review.get("system") == "overseas":
            return None if self.overseas_naval_funded(review, window, phasing) else {"grace_port": None}
        if not review or review["supplied"] or review.get("system") != "continental":
            return None
        outage = self.port_outages[side, site]
        lower = LOWER_PORT.get(review["port_type"])
        return {"grace_port": lower if not from_stock and turn < outage + 2 else None}

    def continental_rearm_available(self, side, site, turn):
        review = self.naval_reviews.get((side, site))
        first = self.continental_munitioning.get((side, site), turn)
        return bool(review and not review["supplied"] and review["facility"] and review.get("system") == "continental"
                    and turn < first + 2)

    def port_service(self, row, *, entries=()):
        from .naval_task_groups import naval_segment

        side, site = row["side"], tuple(row["site"])
        review = self.naval_reviews.get((side, site))
        before = row["counter_changes"][0]["before"]
        operation = row["operation"]
        kind = before.get("naval_port_work", {}).get("kind") if operation == "complete" else operation
        if operation == "complete" and kind in ("dockyard", "fuel_damage", "emergency_dockyard"):
            work = before["naval_port_work"]
            outage = interrupted_port_turns(self.naval_review_timeline.get((side, site), ()),
                                             work["start"][0], row["window"][0])
            if work.get("paid_calendar"):
                from .naval_service import paid_dockyard_turns

                paid = paid_dockyard_turns(entries, work, site, side, row["window"][0], row["nrp_completion_date"],
                                          outages=outage)
                if row["nrp_paid_turns"] != paid or paid < work["ready"] - work["start"][0]:
                    raise ValueError("Only turns with both supply and a paid facility activation advance this repair.")
            elif row["window"][0] < work["ready"] + len(outage):
                raise ValueError("Full repairs are still short of supplied Game Turns after the port outage.")
        if (review and review["supplied"] and review["facility"] and review.get("system") == "overseas"
                and kind not in ("seaworthy", "rearm_aa")
                and not self.overseas_naval_funded(review, row["window"], row.get("phasing_side"))):
            raise ValueError("Fund the supplying Overseas terminal's naval allocation. Without it, munitioning is AA only.")
        if ("base_stores_month" in row or row.get("continental_reserve")) and (not review or review["supplied"]):
            raise ValueError("Dedicated monthly stores require a recorded out-of-supply naval facility.")
        if operation == "emergency_dockyard" and (nation := row.get("emergency_fuel_nation")):
            key = side, nation, site
            if self.fuel.get(key, 0) < row["fp_spent"]:
                raise ValueError("The dockyard owner's stockpile needs 1 Fuel Point for emergency work.")
            self.fuel[key] -= row["fp_spent"]
        if not review or review["supplied"] or kind == "seaworthy":
            return
        if row.get("continental_reserve"):
            segment = (before["naval_port_work"]["ready"] - 1 if operation == "complete"
                       else naval_segment(row["window"]) + int(row["arrived_now"]))
            turn = segment // 4 + 1
            if (kind != "rearm" or row["port_type"] != review["port_type"]
                    or not self.continental_rearm_available(side, site, turn)):
                raise ValueError("This Continental facility has no remaining reserve munitioning window.")
            if operation == "rearm":
                self.continental_munitioning.setdefault((side, site), turn)
                self.book_base_munitioning(site, segment, review["port_type"], doubled=False)
            return
        if kind != "rearm" or not review["facility"] or "base_stores_month" not in row:
            raise ValueError("An out-of-supply naval facility can only make ships seaworthy or rearm from dedicated monthly stores.")
        port_type = review["port_type"]
        effective = "Small Port" if port_type == "Small Port" else "General Port"
        month = tuple(row["base_stores_month"])
        if row["port_type"] != effective or self.base_stores.get((side, site, month), 0) < NAVAL_BASE_NSP[port_type]:
            raise ValueError("Deliver the full monthly NSP requirement to rearm at this naval facility.")
        if operation == "rearm":
            segment = naval_segment(row["window"]) + int(row["arrived_now"])
            self.book_base_munitioning(site, segment, effective, doubled=True)

    def book_base_munitioning(self, site, segment, port_type, *, doubled):
        from .opening_setup import PORT_BASING_CAPACITY

        key = site, segment
        jobs = self.base_munitioning.get(key, 0)
        if jobs >= PORT_BASING_CAPACITY[port_type] * (2 if doubled else 1):
            raise ValueError("The isolated facility's munitioning capacity for this naval segment is committed.")
        self.base_munitioning[key] = jobs + 1

    def capture(self, key, lp, gsp, roll, *, ready_turn=None):
        opposition = self.enemy_stock(key[0], key[2])
        total = sum(q[0] for q in opposition.values()), sum(q[1] for q in opposition.values())
        if not any(total) or total != (lp, gsp):
            raise ValueError("The recorded enemy stock must match the entire remaining stockpile.")
        for old in opposition:
            self.stock.pop(old, None)
        for item in list(self.holds):
            if item[1] in opposition:
                del self.holds[item]
        for item in list(self.captured):
            if item[1] in opposition:
                del self.captured[item]
        taken = captured_amount(lp, gsp, roll)
        if ready_turn is None:
            self.change(key, *taken)
        elif any(taken):
            item = ready_turn, key
            prior = self.captured.get(item, (0, 0))
            self.captured[item] = prior[0] + taken[0], prior[1] + taken[1]
