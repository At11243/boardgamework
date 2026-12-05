"""Aircraft assignments to Air Quartermasters under R16a 15.L.4."""
from fractions import Fraction

from rules.air_transport import transport_ratings


AIR_QM_ASSIGNMENT = "air_qm_assignment"
AIR_QM_INTERDICTION = "air_qm_interdiction"
AIR_QM_FIGHTERS = "air_qm_fighter_interdiction"
AIR_QM_ATTACK_WINDOW = "movement_ground_and_air"
AIR_QM_COMBAT = (AIR_QM_INTERDICTION, AIR_QM_FIGHTERS)
AA_INTERRUPTED_SUPPLY = {"General": "U1", "E1": "U1", "E2": "U2"}


def current_supply_matches(left, right):
    return (left.get("ground_supply") == right.get("ground_supply")
            and left.get("supply_marker") == right.get("supply_marker"))


def offensive_supply_snapshots(entry, window):
    """Find current Offensive commitments made through a route or a separate resource expenditure."""
    if entry["kind"] not in ("supply_system_use", "supply_logistics"):
        return ()
    if entry["kind"] == "supply_logistics" and entry["payload"]["operation"] not in (
            "gsp_offensive", "hq_gsp_offensive", "hq_offensive"):
        return ()
    return tuple(change for change in entry["payload"].get("counter_changes", ())
                 if change.get("before") and change.get("after")
                 and change["after"].get("ground_supply", {}).get("status") == "Offensive"
                 and tuple(change["after"]["ground_supply"]["player_turn"]) == tuple(window))


def same_air_qm_flight(delivery, basis, marker):
    leg = delivery.get("air_qm_legs", {}).get(marker)
    other = basis.get("air_qm_legs", {}).get(marker)
    return bool(leg and other and leg.get("endpoints") == other.get("endpoints"))


def interdicted_supply_status(delivery):
    if delivery["status"] == "Offensive":
        return delivery["counter_changes"][0]["before"]["ground_supply"]["status"]
    return AA_INTERRUPTED_SUPPLY[delivery["status"]]


def assignment_ratings(definition, face):
    reach, capacity = transport_ratings(definition, face)
    code = definition["aircraft"][face]["capacity_code"].strip()
    if code[:-1].isdigit() and code.endswith("*"):
        capacity += Fraction(1, 2)
    return reach, capacity


def holding_location(marker, name):
    return {"kind": "holding", "id": f"air-quartermaster:{marker}", "name": name,
            "reference": "R16a 15.L.4", "hex_key": None,
            "source": {"file": "TSWW_PRODUCTON_RULES_V1_6a.pdf", "edition": "1.6a",
                       "printed_page": 123, "pdf_page": 125}}


def held_by(unit, marker):
    return (unit.get("hex_key") is None
            and (unit.get("off_map_location") or {}).get("id") == f"air-quartermaster:{marker}")


def area_aa_blocks(sources):
    from rules.foundations import to_fraction

    return int(sum(2 * to_fraction(row["light"]) + to_fraction(row["heavy"]) / 2 for row in sources.values()) // 10)


def area_aa_losses(rolls, aircraft, blocks):
    return sum(max(0, roll["value"] - aircraft - blocks) for roll in rolls)


def fighter_interdiction_hits(attack, lift, roll):
    from rules.foundations import floor_whole, to_fraction

    return max(1, floor_whole(to_fraction(attack) - to_fraction(lift) / 5 - roll["value"]))


def remaining_interdiction(entries, window, marker):
    from rules.foundations import to_fraction

    return sum(row["hits"] - sum(to_fraction(source["sp"]) for source in row["recipients"].values())
               for entry in entries if entry["kind"] in AIR_QM_COMBAT and (row := entry["payload"])["marker"] == marker
               and row["window"][:2] == window[:2])
