"""R16a 14.A–B and C16 p10 ground engineering calculations."""
from fractions import Fraction
from math import ceil

from rules.foundations import to_fraction
from rules.engineer_support import RIVER_HQ_OPERATIONS, SUPPORT_OPERATIONS, validate_engineer_support_history
from rules.naval_gunfire import recorded_bombardments

FORMATION_EVENT = "formation_change"
ENGINEERING_EVENT = "engineering_work"
GROUND_WORK = "movement_ground_and_air"
ROAD_STAGES = ("Unbuilt", "Track", "Gravel Road", "Tarmac Road")
PRINTED_ROADS = (*ROAD_STAGES[1:], "Metalled Road")
BRIDGE_SABOTAGE = "sabotage_bridge"
BRIDGE_OPERATIONS = ("review_bridge", "repair_bridge", "reconnect_bridge", "rebuild_bridge", "demolish_bridge",
                     BRIDGE_SABOTAGE)
IMMEDIATE_BRIDGE_OPERATIONS = ("review_bridge", "demolish_bridge", BRIDGE_SABOTAGE)
FACILITY_WORK = ("review_naval_facility", "record_naval_facility_hits", "demolish_naval_facility", "repair_naval_facility")
INDUSTRIAL_WORK = ("record_factory_hits", "repair_factory")
NAVAL_ENGINEERING_FACILITIES = ("Shipbuilding centre", "Shipyard", "Naval dockyard", "Naval base", "Magazine")
WORK_OPERATIONS = ("build_airfield", "build_airstrip", "repair_airbase", "register_road", "upgrade_road", "demolish_port",
                   "record_port_hits",
                   *BRIDGE_OPERATIONS, *FACILITY_WORK, *INDUSTRIAL_WORK, *SUPPORT_OPERATIONS, *RIVER_HQ_OPERATIONS)
FORMATION_PHASES = {
    "split": (GROUND_WORK, "pursuit_movement"),
    "reassemble": (GROUND_WORK, "pursuit_movement"),
    "assemble_arko": ("initial_administration",),
    "disassemble_arko": ("initial_administration", "air_return"),
}


def work_rate(base, size, weather, mud, *, mud_exempt=False, flood=False, freezing=False):
    if size not in (Fraction(1, 2), 1, 2):
        raise ValueError("Review the engineer's battalion, regiment or brigade size.")
    if weather not in ("G", "P", "S") or type(mud) is not bool:
        raise ValueError("Review the site's weather and mud before committing work.")
    return (to_fraction(base) / size * (2 if weather == "S" else 1)
            * (2 if mud and not mud_exempt else 1) * (3 if flood else 1) * (4 if freezing else 1))


def engineering_bai_cost(level):
    if type(level) is not int or level not in range(5):
        raise ValueError("Choose a reviewed BAI level from zero to four.")
    return (0, 1, Fraction(3, 2), 2, 3)[level]


def road_stage_cost(terrain, edge, *, vegetation="", edge_vegetation="", river="", existing_bridge=False):
    base = {"Clear": 3, "Hills": 6, "Mountain": 12, "Swamp": 12}.get(terrain)
    surcharge = {"None": 0, "Hills": 3, "Escarpment": 6, "Mountain": 12}.get(edge)
    scale = {"": 1, "Woods": Fraction(5, 4), "Jungle": Fraction(3, 2)}
    bridge = {"": 0, "Minor River": 3, "Major River": 18}.get(river)
    if base is None or surcharge is None or vegetation not in scale or edge_vegetation not in scale or bridge is None:
        raise ValueError("Review the road terrain, hexside and river class.")
    return ceil(base * scale[vegetation]) + ceil(surcharge * scale[edge_vegetation]) + (0 if existing_bridge else bridge)


def arko_strength(battalions):
    if len(battalions) != 3 or any(rating not in ((1, 2), (2, 2)) for rating in battalions):
        raise ValueError("AX-OB §16 needs three eligible 1-2-x or 2-x heavy artillery battalions.")
    return 6, 3 + sum(attack == 2 for attack, _ in battalions)


def engineering_records(entries):
    for entry in entries:
        if entry["kind"] == ENGINEERING_EVENT:
            yield entry["payload"]


def road_stages(entries):
    return {frozenset((tuple(row["site"]), tuple(row["end"]))): row["stage"]
            for row in engineering_records(entries) if row["operation"] in ("register_road", "upgrade_road")}


def campaign_road_links(stages, start, finish, links):
    stage = stages.get(frozenset((start, finish)))
    if stage is None:
        return links
    retained = [link for link in links or () if link not in PRINTED_ROADS]
    return retained if stage == "Unbuilt" else [*retained, stage]


def validate_project_history(entries):
    validate_engineer_support_history(entries)
    roads, bridges = {}, {}
    attempts = set()
    for row in engineering_records(entries):
        operation = row["operation"]
        if operation in ("register_road", "upgrade_road"):
            edge = frozenset((tuple(row["site"]), tuple(row["end"])))
            previous = roads.get(edge)
            if (operation == "register_road" and previous is not None or operation == "upgrade_road"
                    and (previous is None or ROAD_STAGES.index(row["stage"]) != ROAD_STAGES.index(previous) + 1)):
                raise ValueError("Road history must advance one stage from its reviewed starting condition.")
            roads[edge] = row["stage"]
        if operation in BRIDGE_OPERATIONS:
            edge = frozenset((tuple(row["site"]), tuple(row["end"])))
            previous = bridges.get(edge)
            if operation not in ("review_bridge", "demolish_bridge"):
                if (previous is None or row["bridge_class"] != previous["bridge_class"]
                        or row["prior_hits"] != previous["hits"] or row["prior_connected"] != previous["connected"]):
                    raise ValueError("Engineering work must match the bridge's previous condition.")
                if operation == BRIDGE_SABOTAGE:
                    attempt = (tuple(row["window"][:2]), row["unit_id"], edge)
                    if attempt in attempts:
                        raise ValueError("This commando already attempted this bridge during this Combat Phase.")
                    attempts.add(attempt)
                    if not row["success"]:
                        continue
                if operation == "repair_bridge" and (row["hits"] != previous["hits"] - 1
                                                      or row["connected"] != previous["connected"]):
                    raise ValueError("An ordinary bridge repair removes exactly one hit.")
                if operation == "reconnect_bridge" and (row["hits"] or previous["hits"] or previous["connected"]
                                                       or not row["connected"] and "roll" not in row):
                    raise ValueError("Only a restored bridge with an interrupted line can be reconnected.")
                if operation == "rebuild_bridge":
                    elapsed = row["elapsed"]
                    if elapsed and (previous["operation"] != operation or row["window"][0] != previous["window"][0] + 1
                                    or elapsed != previous["elapsed"] + 1 or row["engineers"] != previous["engineers"]
                                    or row["duration"] != previous["duration"]):
                        raise ValueError("A timed rebuild needs consecutive turns with the same assigned engineers.")
                    if previous["hits"] != 3 or row["hits"] != (0 if elapsed == row["duration"] else 3):
                        raise ValueError("A destroyed major bridge remains closed until its rebuild is complete.")
            bridges[edge] = row
    naval_facility_works(entries)
    factory_damage(entries)


def factory_damage(entries):
    damage = {}
    for row in engineering_records(entries):
        if row["operation"] == "record_factory_hits":
            uid, amount = row["factory_ids"][0], row["factory_hits"]
            damage[uid] = damage.get(uid, 0) + amount * 2
        elif row["operation"] == "repair_factory":
            for uid, work in zip(row["factory_ids"], row["factory_work"]):
                if damage.get(uid, 0) < work or damage.get(uid, 0) == 1 and work != 1:
                    raise ValueError("The factory has insufficient production damage awaiting this repair.")
                damage[uid] -= work
    return damage


def production_hits(entries, factory_id):
    return ceil(Fraction(factory_damage(entries).get(factory_id, 0), 2))


def slave_labour_allowance(entries, game_turn, opposing_work_side):
    return 2 if any(row.get("labour") == "slave" and row["side"] == opposing_work_side
                    and row["window"][0] == game_turn for entry in entries
                    if entry["kind"] in (ENGINEERING_EVENT, "field_fortification") for row in (entry["payload"],)) else 0


def naval_facility_works(entries):
    ledger = {}
    for entry in entries:
        if entry["kind"] == "naval_gunfire":
            for attack in recorded_bombardments(entry["payload"]):
                if attack["target"] == "naval_facility":
                    key = tuple(attack["site"]), attack["facility"]
                    if key not in ledger:
                        raise ValueError("Review the separate naval facility before allocating bombardment hits to it.")
                    ledger[key]["hits"] += attack["hits"]
            continue
        if entry["kind"] == "port_restoration" and entry["payload"]["operation"] == "allocate_demolition":
            row = entry["payload"]
            for target, hits in row["allocations"].items():
                if target == "Port":
                    continue
                key = tuple(row["site"]), target
                if key not in ledger:
                    raise ValueError("Review the separate naval facility before allocating demolition hits to it.")
                ledger[key]["hits"] += hits
            continue
        if entry["kind"] != ENGINEERING_EVENT:
            continue
        row = entry["payload"]
        operation = row["operation"]
        if operation not in FACILITY_WORK:
            continue
        key = tuple(row["site"]), row["facility"]
        if operation == "review_naval_facility":
            if key in ledger:
                raise ValueError("This naval facility already has a reviewed condition.")
            ledger[key] = {"printed": row["capacity"], "hits": row["facility_hits"], "repairs": []}
        elif key not in ledger:
            raise ValueError("First review the naval facility's capacity and damage.")
        elif operation == "demolish_naval_facility":
            ledger[key]["hits"] += 2
        elif operation == "record_naval_facility_hits":
            ledger[key]["hits"] += row["facility_hits"]
        else:
            state = ledger[key]
            if state["hits"] <= len(state["repairs"]):
                raise ValueError("This naval facility has no unassigned damage to repair.")
            state["repairs"].append(row["window"][0] + 1)
    return ledger


def facility_remaining_capacity(state, game_turn):
    repair, build = state["printed"]
    damage = state["hits"] - sum(due <= game_turn for due in state["repairs"])
    return tuple(max(Fraction(original, 10), original - damage) for original in (repair, build))
