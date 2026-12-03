"""Recorded Soviet political orders. R16a 17.C.10.j, printed pp160–161."""

from rules.dice import validate_roll


ORDER_227 = "order_227"
ORDER_270 = "order_270"
STAVKA_WITHDRAWAL = "stavka_withdrawal"
SOVIET_POCKET_SURRENDER = "soviet_opening_pocket_surrender"
OPENING_AIR_REVIEW = "soviet_opening_air_review"
SOVIET_MOVEMENT_WINDOWS = ("movement_ground_and_air", "reaction_movement", "pursuit_movement")
VORONEZH_CORE = (
    ("Map 8", "FB-QF", 18, 99),   # QF:1733
    ("Map 9", "FB-QF", 18, 1),    # QF:1833
)
ROSTOV_CORE = (
    ("Map 9", "FB-QF", 42, 3),    # QF:2009
    ("Map 9", "FB-QF", 42, 4),    # QF:2109
)
STALINGRAD_CORE = (
    ("Map 9", "FB-RF", 30, 17),   # RF:0520
    ("Map 9", "FB-RF", 31, 16),   # RF:0419
)


def stavka_limit(value, order=ORDER_227):
    if order == ORDER_270:
        return 1 if value <= 3 else 0
    if value <= 8:
        return 0
    return 2 if value == 9 else None


def stavka_outcome(value, order=ORDER_227):
    if order == ORDER_270:
        return "Retreat or withdrawal limited to one hex" if value <= 3 else "Retreat or withdrawal denied"
    if value <= 8:
        return "Voluntary withdrawal denied"
    if value == 9:
        return "Voluntary withdrawal limited to two hexes within available MPs"
    return "Freedom of manoeuvre"


def soviet_regained_initiative(entry):
    if entry["kind"] != "initiative_check":
        return False
    row = entry["payload"]
    return row["before_turn"]["side_order"][0] == "axis" and row["after_turn"]["side_order"][0] == "allied"


def active_order_227(entries):
    for entry in reversed(entries):
        if entry["kind"] == ORDER_227:
            return entry["payload"]
        if soviet_regained_initiative(entry):
            return None
    return None


def active_order_270(entries, game_turn, *, cev=False):
    duration = 4 if cev else 6
    return next((entry["payload"] for entry in reversed(entries) if entry["kind"] == ORDER_270
                 and 0 <= game_turn - entry["payload"]["window"][0] < duration), None)


def validate_soviet_order_history(entries):
    issued = active = False
    commissar_start = None
    sites, counters = set(), set()
    denied_attacks = {}
    air_distances, air_attempts = {}, set()
    for entry in entries:
        kind = entry["kind"]
        if kind == OPENING_AIR_REVIEW:
            row = entry["payload"]
            site = tuple(row["site"])
            if row["operation"] == "front":
                air_distances[site] = row["distance"]
            else:
                stamp = tuple(row["window"][:2]), row["unit_id"]
                if air_distances.get(site, 51) > 50 or stamp in air_attempts:
                    raise ValueError("Review the June II frontline airbase and roll once per fighter per Player Turn.")
                air_attempts.add(stamp)
        elif kind == ORDER_227:
            if issued:
                raise ValueError("The Soviets can issue Order No. 227 once in the campaign.")
            issued = active = True
        elif kind == ORDER_270:
            if commissar_start is not None:
                raise ValueError("The Soviets can issue Order No. 270 once in the campaign.")
            commissar_start = entry["payload"]["window"][0]
        elif soviet_regained_initiative(entry):
            active = False
        elif kind == STAVKA_WITHDRAWAL:
            row = entry["payload"]
            phase = tuple(row["window"])
            order = row.get("order", ORDER_227)
            stamped_site = phase, tuple(row["origin"])
            stamped_units = {(phase, uid) for uid in row["units"]}
            if (order == ORDER_227 and not active or order == ORDER_270
                    and (commissar_start is None or not 0 <= phase[0] - commissar_start < 6)):
                raise ValueError("STAVKA withdrawal rolls require the recorded political order to be active.")
            if stamped_site in sites or (order == ORDER_227 and stamped_units & counters):
                raise ValueError("This hex or one of these counters already has a STAVKA result for this substep.")
            sites.add(stamped_site)
            if order == ORDER_227:
                counters.update(stamped_units)
            elif row.get("attack_id") and row.get("roll", {}).get("value", 0) >= 4:
                denied_attacks[row["attack_id"]] = row
        elif kind == "combat_stavka":
            row = entry["payload"]
            denial = denied_attacks.pop(row["attack_id"], None)
            before = row["before_turn"]
            if (denial is None or denial["window"] != [before["game_turn"], before["player_turn_index"], "combat_resolution"]
                    or not set(row["defenders"]).issubset(denial["units"])):
                raise ValueError("Order No. 270 casualties require the recorded denial for this attack.")


def validate_soviet_order_event(kind, row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or not isinstance(row.get("ruling"), str) or not row["ruling"].strip():
        raise ValueError("Record the reviewed Soviet political or withdrawal evidence.")
    window = row.get("window")
    if (not isinstance(window, list) or len(window) != 3 or type(window[0]) is not int or window[0] < 1
            or type(window[1]) is not int or window[1] not in (0, 1) or not isinstance(window[2], str)):
        raise ValueError("Invalid Soviet political order window.")

    def site(raw):
        if (not isinstance(raw, (list, tuple)) or len(raw) != 4 or not all(isinstance(x, str) for x in raw[:2])
                or not all(type(x) is int for x in raw[2:])):
            raise ValueError("Record a valid campaign hex for this order.")
        key = canonical_key(raw)
        if hexes is not None and key not in hexes:
            raise ValueError("The Soviet political order references a missing campaign hex.")
        return list(key)

    if kind in (ORDER_227, ORDER_270):
        date = row.get("date")
        if (not isinstance(date, list) or len(date) != 3 or type(date[0]) is not int or type(date[1]) is not int
                or not 1 <= date[1] <= 12 or date[2] not in ("I", "II") or window[2] != "initial_supply_and_events"):
            raise ValueError("Issue the Soviet political order during Initial Phase supply.")
        if kind == ORDER_270:
            if date[0] != 1941 or date[1] > 9:
                raise ValueError("Issue Order No. 270 during 1941 through September II.")
            return row
        distance = row.get("distance")
        if date[0] != 1942 or type(distance) is not int or not 0 <= distance <= 5:
            raise ValueError("Issue Order No. 227 in the Soviet Initial Phase during 1942 with the Stalingrad condition met.")
        return {**row, "approach": site(row.get("approach"))}
    units = row.get("units")
    roll = validate_roll(row.get("roll"))
    origin, threat = site(row.get("origin")), site(row.get("threat"))
    order, attack = row.get("order", ORDER_227), row.get("attack_id")
    valid_window = window[2] == "combat_resolution" and order == ORDER_270 and isinstance(attack, str) and bool(attack)
    valid_window = valid_window or window[2] in SOVIET_MOVEMENT_WINDOWS and attack is None
    if (not valid_window or order not in (ORDER_227, ORDER_270) or origin == threat
            or not isinstance(units, list) or not units or any(not isinstance(uid, str) or not uid for uid in units)
            or units != sorted(set(units)) or roll["roll_type"] != "1D10" or row.get("outcome") != stavka_outcome(roll["value"], order)):
        raise ValueError("The reviewed withdrawal must cover a Soviet stack and match its one D10 result.")
    return {**row, "origin": origin, "threat": threat, "roll": roll}
