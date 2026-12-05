"""Aircraft basing on ships under R16a 5.C.6.f, 8.K.1 and 9.H."""
from fractions import Fraction
import re

from rules.foundations import to_fraction
from rules.naval_task_groups import TASK_GROUP_WINDOWS, with_ship_fuel, ship_fuel


CARRIER_AIR = "carrier_air_operation"
FLIGHT_DECKS = {"CV", "CVL", "CVE", "CVLS", "CVES"}
FLOAT_DECKS = {"CVF", "CVS", "CAV", "BBV"}
SHIP_LAUNCH_DECKS = {"BBV", "CAV", "CLV", "CVF"}
DECK_TYPES = FLIGHT_DECKS | FLOAT_DECKS | SHIP_LAUNCH_DECKS
SHIP_LAUNCH_FACILITIES = {"Naval base", "Naval dockyard"}


def deck_capacity(printed):
    value = str(printed or "").strip().upper()
    if re.fullmatch(r"\*[AR]*", value):
        return Fraction(1, 4)
    match = re.fullmatch(r"([0-9]+)([AR]*)", value)
    if not match:
        raise ValueError("Review a numerical squadron capacity on the ship's active face.")
    return Fraction(int(match[1]), 2)


def operating_deck_capacity(printed, group, ship, support=None):
    capacity = deck_capacity(printed)
    if support is None:
        return capacity
    if (capacity != Fraction(1, 4) or not isinstance(support, dict) or support.get("ship") == ship
            or support.get("ship") not in group["members"] or deck_capacity(support.get("capacity")) != capacity):
        raise ValueError("Pair two reviewed quarter-capacity carriers sailing in the same task group.")
    return 2 * capacity


def eligible_deck_aircraft(deck_type, aircraft_type, codes, *, transport=False):
    if (deck_type not in DECK_TYPES or not isinstance(aircraft_type, str)
            or aircraft_type in ("", "G", "UNKNOWN", "N/A") or not isinstance(codes, str)):
        return False
    if transport:
        return deck_type in {"CV", "CVL", "CVE", "CVLS"} and aircraft_type == "F" and "C" not in codes
    if ship_launch_only(deck_type, codes):
        return True
    if deck_type in FLOAT_DECKS:
        return "F" in codes and aircraft_type == "F"
    return deck_type in FLIGHT_DECKS and "C" in codes


def ship_launch_only(deck_type, codes):
    return deck_type in SHIP_LAUNCH_DECKS and "Y" in codes


def deck_mission_type(aircraft_type, mission):
    types = aircraft_type.split("/")
    eligible = "F" if mission == "cap" else "ABD"
    return next((kind for kind in types if kind and kind[-1] in eligible), None)


def carrier_damage_check(year, navy, soviet_famine, die):
    """R16a 13.M.3. One Naval Success check after a damaged carrier's combat."""
    from rules.naval_combat import maneuver_efficiencies, naval_success

    nem = maneuver_efficiencies(year, [navy, None], soviet_famine=soviet_famine)[0]
    if nem is None:
        raise ValueError("Review the damaged carrier's navy for the aircraft-loss check.")
    result = naval_success(die["value"], nem)
    return {"roll": die, "nem": nem, "result": result, "squadrons": int(result != "S")}


def cap_orders(entries, turn):
    """Replay active patrols, including the existing explicit deck launch."""
    active = {}
    for entry in entries:
        row = entry.get("payload")
        if not isinstance(row, dict) or row.get("window", [])[:2] != turn:
            continue
        kind = entry["kind"]
        if kind == "naval_air_assignment":
            uid = row["unit_id"]
            if row["role"] == "cap":
                active[uid] = {"source": entry["action_id"], "ship": row["carrier"], "side": row["side"]}
            else:
                active.pop(uid, None)
        elif kind == CARRIER_AIR and row["operation"] == "launch" and row["mission"] == "cap":
            uid = row["aircraft"]
            active[uid] = {"source": entry["action_id"], "ship": row["ship"], "side": row["side"]}
        elif kind == "naval_air_strike" and (defense := row.get("defense")) and defense.get("cap"):
            outcomes = defense["formation"]["result"]["outcomes"]
            for uid in defense["cap"]:
                if outcomes[uid]["return"] or not outcomes[uid]["steps"]:
                    active.pop(uid, None)
        elif kind == "air_recovery":
            active.pop(row["unit_id"], None)
    return active


def deck_load(capacity, occupants, uid, wings, *, transport=False):
    if not isinstance(occupants, dict) or any(
            not isinstance(record, dict) or type(record.get("transport")) is not bool
            or to_fraction(record.get("wings")) not in (Fraction(1, 2), Fraction(1))
            for record in occupants.values()):
        raise ValueError("Review the face and strength of each embarked aircraft.")
    if transport:
        if any(record["transport"] for other, record in occupants.items() if other != uid):
            raise ValueError("This carrier may transport one land-based fighter group.")
    else:
        existing = sum(to_fraction(record["wings"]) for other, record in occupants.items()
                       if other != uid and not record["transport"])
        if existing + to_fraction(wings) > capacity:
            raise ValueError("The aircraft exceeds the ship's reviewed basing capacity in squadrons.")


def deck_fuel(group, ship, cost):
    if type(cost) is not int or not 0 <= cost <= 1 or ship not in group.get("members", ()):
        raise ValueError("Charge the deck operation to its recorded ship.")
    if not cost:
        return group
    if ship_fuel(group, ship) < cost:
        raise ValueError("The ship needs 1 SMA for this carrier operation.")
    return with_ship_fuel(group, {uid: ship_fuel(group, uid) - int(uid == ship) for uid in group["members"]})


def require_ready_deck(row, unit, window, wings, *, repeat=False):
    ship, group = row["ship"], row["before_group"]
    ready = unit.get("deck_ready") or {}
    size_matches = ready.get("wings") == wings or (
        repeat and 0 < to_fraction(wings) <= to_fraction(ready.get("wings", "0")))
    if (unit.get("naval_air_home") != ship or unit.get("air_base") or group["port"] or unit.get("deck_transport")
            or window[2] not in TASK_GROUP_WINDOWS or unit.get("mission")
            or unit.get("last_air_mission", {}).get("player_turn") == window[:2] and not repeat
            or ready.get("ship") != ship or ready.get("player_turn") != window[:2] or not size_matches):
        raise ValueError("A carrier sortie requires an unspent, reviewed aircraft aboard an operating ship at sea.")
    capacity = operating_deck_capacity(row["capacity"], group, ship, row.get("support_deck"))
    deck_load(capacity, row["occupants"], unit["unit_id"], wings)


def carrier_air_outcome(row, old):
    """Apply only basing, readiness, or sortie state to an aircraft instance."""
    operation, ship = row["operation"], row["ship"]
    window = row["window"]
    stationed = old.get("naval_air_home") == ship and not old.get("air_base")
    state = dict(old)
    cost = 0
    ship_launched = ship_launch_only(row.get("deck_type"), row.get("codes") or "")
    if operation in ("board", "fly_off"):
        if old.get("mission") or old.get("last_air_mission", {}).get("player_turn") == window[:2]:
            raise ValueError("An aircraft that has already flown cannot change its carrier basing this Player Turn.")
        if to_fraction(row["range"]) < row["distance"]:
            raise ValueError("The shore base must be within the aircraft's printed range.")
        if operation == "board":
            if stationed or old.get("naval_air_home") or old["hex_key"] != tuple(row["shore"]["hex_key"]):
                raise ValueError("Embark a shore-based aircraft from the reviewed airbase.")
            if not row["before_group"]["port"] and window[2] not in TASK_GROUP_WINDOWS:
                raise ValueError("Rejoin a carrier at sea during a naval movement segment.")
            if ship_launched and (not row["before_group"]["port"] or old["hex_key"] != tuple(row["site"])
                                  or row.get("ship_launch_facility") not in SHIP_LAUNCH_FACILITIES):
                raise ValueError("Load Code Y aircraft from the same friendly Naval Base or Dockyard (15.X and 5.B.4.s).")
            capacity = operating_deck_capacity(row["capacity"], row["before_group"], ship, row.get("support_deck"))
            deck_load(capacity, row["occupants"], old["unit_id"], row["wings"], transport=row["transport"])
            if row["transport"] and not row["before_group"]["port"]:
                raise ValueError("Land-based fighters must embark in port as transport cargo.")
            state.update(hex_key=None, air_base=None, naval_air_home=ship, deck_transport=row["transport"])
            if row.get("support_deck") and not row["transport"]:
                state["deck_partner"] = row["support_deck"]["ship"]
            if row.get("shore_ready") and not row["transport"]:
                state["deck_ready"] = {"player_turn": window[:2], "wings": row["wings"], "ship": ship}
            cost = int(not row["before_group"]["port"])
        else:
            at_sea = not row["before_group"]["port"]
            if not stationed or at_sea and (not ship_launched or window[2] not in TASK_GROUP_WINDOWS):
                raise ValueError("Fly ashore from a carrier in a friendly port.")
            state.update(hex_key=tuple(row["shore"]["hex_key"]), air_base=row["shore"], stack_order=row["stack_order"])
            for field in ("naval_air_home", "deck_partner", "deck_transport", "deck_ready"):
                state.pop(field, None)
            if ship_launched and at_sea:
                require_ready_deck(row, old, window, row["wings"])
                cost = 1
                state["last_air_mission"] = {"kind": "transfer", "player_turn": window[:2]}
    elif operation == "review":
        if not stationed or window[2] != "initial_air_and_naval_coop" or old.get("deck_transport"):
            raise ValueError("Review an embarked operating aircraft during Initial Air Pool Balancing.")
        capacity = operating_deck_capacity(row["capacity"], row["before_group"], ship, row.get("support_deck"))
        deck_load(capacity, row["occupants"], old["unit_id"], row["wings"])
        state.update(hex_key=None, deck_transport=False, air_base=None)
        state["deck_ready"] = {"player_turn": window[:2], "wings": row["wings"], "ship": ship}
    elif operation == "launch":
        require_ready_deck(row, old, window, row["wings"])
        if row.get("mission_type") != deck_mission_type(row["aircraft_type"], row["mission"]):
            raise ValueError("Record the eligible printed aircraft type committed to the sortie.")
        if row["mission"] == "cap":
            if row["deck_type"] not in FLIGHT_DECKS or not row["mission_type"] or row["distance"] != 0:
                raise ValueError("Carrier CAP needs a carrier-capable fighter in its own sea zone.")
        elif row["mission"] == "strike":
            if not row["mission_type"] or "I" in row["codes"]:
                raise ValueError("A reviewed strike requires an eligible bombing type and may not use Code I.")
            if to_fraction(row["range"]) < row["distance"]:
                raise ValueError("The reviewed strike destination is beyond Normal range.")
            cost = 1
        else:
            raise ValueError("Record carrier CAP or a reviewed strike.")
        state["last_air_mission"] = {"kind": CARRIER_AIR, "player_turn": window[:2]}
    else:
        raise ValueError("Choose a supported carrier basing operation.")
    return state, deck_fuel(row["before_group"], ship, cost), cost
