"""Day strategic bombing and fuel damage, R16a 8.H.1–6 and 14.B.3.h."""

from fractions import Fraction
from math import ceil

from rules.dice import validate_roll
from rules.foundations import to_fraction
from rules.foundations import ceil_whole


STRATEGIC_STRIKE = "strategic_strike"
OIL_THRESHOLDS = {"oilfield": 8, "production": 4}
SIGNIFICANT_DAMAGE_SUCCESS = 7  # C16 p11 Success Table, unmodified S result
WEATHER_FACTOR = {"Good": Fraction(1), "Poor": Fraction(9, 10), "Severe": Fraction(1, 2)}
OTHER_ENGINEERING_EVENTS = {"rail_work", "yard_repair", "port_repair", "coastal_emplacement", "field_fortification", "engineering_work",
                            "soviet_factory_commission"}


def targeted_factors(surviving, year, weather, bomber_group):
    return flight_factors([(surviving, bomber_group)], year, weather)


def flight_factors(payloads, year, weather):
    if year not in (1941, 1942, 1943) or weather not in WEATHER_FACTOR:
        raise ValueError("Review the daytime strike year, target flying weather and remaining targeted factors.")
    accuracy = {"western_hb": Fraction(2 if year < 1943 else 4, 10), "other_bombers": Fraction(3, 10)}
    total = Fraction()
    for payload, bomber_group in payloads:
        if bomber_group not in accuracy or to_fraction(payload) < 0:
            raise ValueError("Select the applicable C16 Strategic Day Bombing Accuracy row and nonnegative factors.")
        total += to_fraction(payload) * accuracy[bomber_group]
    return ceil(total * WEATHER_FACTOR[weather])


def strategic_after_defense(payload, air_result, aa_result, *, extra_return=False):
    """Split the post-ATAC bomb load under R16a 12.D.1, printed p86."""
    payload = to_fraction(payload)
    if air_result in ("2", "2R") or aa_result == "2":
        return Fraction(), Fraction()
    payload *= {"R": Fraction(1, 4), "R*": Fraction(1, 2)}.get(air_result, 1)
    if aa_result == "R" or extra_return:
        return Fraction(), payload * Fraction(3, 4)
    if aa_result in ("1", "1R") and air_result not in ("R", "R*"):
        payload /= 2
        dispersed = min(payload, ceil_whole(payload / 2))
    elif aa_result in ("R*", "1", "1R"):
        dispersed = min(payload, ceil_whole(payload / 4))
    else:
        dispersed = Fraction()
    return payload - dispersed, dispersed


def oil_strike_hits(kind, factors, percentile=None):
    threshold = OIL_THRESHOLDS.get(kind)
    if not threshold or type(factors) is not int or factors < 0:
        raise ValueError("Use the printed target type and rounded targeted bombing factors.")
    whole, remainder = divmod(factors, threshold)
    if remainder:
        if type(percentile) is not int or not 1 <= percentile <= 100:
            raise ValueError("Resolve the fractional hit using percentile dice.")
        return whole + int(percentile <= ceil(Fraction(100 * remainder, threshold)))
    if percentile is not None:
        raise ValueError("An integral bombing result requires no percentile roll.")
    return whole


def oil_damage(kind, hits, previous, success, duration):
    checks = hits // 5
    if (kind not in OIL_THRESHOLDS or type(previous) is not int or not 0 <= previous <= 3
            or not isinstance(success, list) or not isinstance(duration, list) or len(success) != checks):
        raise ValueError("Use one significant-damage check per five hits.")
    rolls = [validate_roll(roll) for roll in success]
    durations = [validate_roll(roll) for roll in duration]
    accepted = min(3 - previous, sum(roll["value"] >= SIGNIFICANT_DAMAGE_SUCCESS for roll in rolls))
    if len(durations) != accepted or any(roll["roll_type"] != "1D10" for roll in rolls + durations):
        raise ValueError("Record a duration D10 for each accepted significant damage result.")
    return accepted, sum(ceil(roll["value"] / (2 if kind == "oilfield" else 3)) for roll in durations)


def oil_state(entries, facility):
    state = {"hits": 0, "segments": 0, "required": 0, "completed": 0, "last_repair": None}
    for entry in entries:
        if entry["kind"] != STRATEGIC_STRIKE:
            continue
        row = entry["payload"]
        if row.get("facility") != facility:
            continue
        if row["operation"] == "oil":
            state["hits"] += row["hits"]
            if row["added_turns"]:
                state.update(segments=state["segments"] + row["new_damage"],
                             required=state["required"] - state["completed"] + row["added_turns"], completed=0)
        elif row["operation"] == "repair":
            state["completed"] += 1
            state["last_repair"] = row["window"][0]
            if state["completed"] == state["required"]:
                state.update(segments=0, required=0, completed=0)
    return state


def oil_production(entries, facility, nominal, player_turn, side_order):
    nominal = to_fraction(nominal)
    state = oil_state(entries, facility)
    multiplier = Fraction(state["completed"], state["required"]) if state["required"] else Fraction(1)
    turn_ordinal = 2 * player_turn[0] + player_turn[1]
    previous_hits = sum(row["hits"] for event in entries if event["kind"] == STRATEGIC_STRIKE
                        for row in (event["payload"],)
                        if row["operation"] == "oil" and row["facility"] == facility
                        and 2 * row["window"][0] + row["window"][1] == turn_ordinal - 1
                        and side_order[player_turn[1]] != row["side"])
    return max(Fraction(), nominal * multiplier - (previous_hits // 2) * 5)


def validate_oil_allocation(entries, row):
    from rules.resources import RESOURCE_EVENT

    window = row["window"][:2]
    for facility, category in (("oilfield", "field_category"), ("refinery", "refinery_category")):
        uid = row[facility]
        available = oil_production(entries, uid, row[category] * 200, window, row["side_order"]) / 200
        prior = sum(to_fraction(item["oil_points"]) for entry in entries if entry["kind"] == RESOURCE_EVENT
                    for item in (entry["payload"],) if item["operation"] == "refine_oil"
                    and item["window"][0] == window[0] and item[facility] == uid)
        if prior + to_fraction(row["oil_points"]) > available:
            raise ValueError(f"The {facility} has only {max(0, available - prior)} available Oil Points after damage and prior allocations.")


def engineering_workers(row):
    people = {change["unit_id"] for change in row.get("counter_changes", ())}
    if row.get("counter_change"):
        people.add(row["counter_change"]["unit_id"])
    people.update(row[key] for key in ("engineer_id", "unit_id") if isinstance(row.get(key), str))
    return people


def oil_repair_commitments(entries, game_turn):
    from rules.engineer_support import SUPPORT_OPERATIONS

    committed = set()
    for entry in entries:
        kind = entry["kind"]
        if kind != STRATEGIC_STRIKE and kind not in OTHER_ENGINEERING_EVENTS:
            continue
        row = entry["payload"]
        if not row.get("window") or row["window"][0] != game_turn:
            continue
        if kind == STRATEGIC_STRIKE and row["operation"] == "repair":
            committed.update(row["engineers"])
        elif kind in OTHER_ENGINEERING_EVENTS:
            committed.update(engineering_workers(row))
            if kind == "engineering_work":
                if row["operation"] in SUPPORT_OPERATIONS[:-1]:
                    committed.update(member["unit_id"] for member in row["engineers"])
                elif row["operation"] == "rebuild_bridge" and row["hits"]:
                    committed.update(row["engineers"])
    return committed


def validate_strategic_history(entries):
    from rules.engineer_support import SUPPORT_OPERATIONS, active_engineer_support

    strikes, prefix = set(), []
    committed, other_work, bridge_rebuild = set(), set(), set()
    for entry in entries:
        if entry["kind"] in OTHER_ENGINEERING_EVENTS:
            row = entry["payload"]
            window = row.get("window")
            if window:
                stamp = {(window[0], uid) for uid in engineering_workers(row)}
                support = active_engineer_support(prefix, {row.get("side"): window[:2]})
                supporting = {(window[0], member["unit_id"]) for _, assignment in support.values()
                              for member in assignment["engineers"]}
                if stamp & (committed | bridge_rebuild | supporting):
                    raise ValueError("Engineers assigned to oil or bridge rebuilding cannot perform other engineering work this Game Turn.")
                other_work.update(stamp)
                if entry["kind"] == "engineering_work" and row["operation"] in SUPPORT_OPERATIONS[:-1]:
                    assignment = {(window[0], item["unit_id"]) for item in row["engineers"]}
                    if assignment & (committed | bridge_rebuild | other_work | supporting):
                        raise ValueError("An assigned beach or bridge engineer has another engineering commitment.")
                    other_work.update(assignment)
                if entry["kind"] == "engineering_work" and row["operation"] == "rebuild_bridge" and row["hits"]:
                    assignment = {(window[0], uid) for uid in row["engineers"]}
                    if assignment & (committed | bridge_rebuild | other_work | supporting):
                        raise ValueError("An engineer already worked on another project during this Game Turn.")
                    bridge_rebuild.update(assignment)
                    other_work.update(assignment)
        if entry["kind"] == STRATEGIC_STRIKE:
            row = entry["payload"]
            operation = row["operation"]
            if operation != "repair":
                stamp = row["reference"].casefold()
                if stamp in strikes:
                    raise ValueError("This strategic mission reference was already recorded.")
                strikes.add(stamp)
            if operation in ("oil", "repair"):
                state = oil_state(prefix, row["facility"])
                if operation == "oil" and row["previous_damage"] != state["segments"]:
                    raise ValueError("The oil strike must use the facility's current significant damage.")
                if operation == "repair" and (state["required"] <= state["completed"] or state["last_repair"] == row["window"][0]):
                    raise ValueError("Repair at most one turn of outstanding damage per Game Turn.")
                if operation == "repair":
                    stamp = {(row["window"][0], uid) for uid in row["engineers"]}
                    support = active_engineer_support(prefix, {row["side"]: row["window"][:2]})
                    supporting = {(row["window"][0], member["unit_id"]) for _, assignment in support.values()
                                  for member in assignment["engineers"]}
                    if stamp & (committed | other_work | supporting):
                        raise ValueError("The construction engineers are already committed to another job this Game Turn.")
                    committed.update(stamp)
        prefix.append(entry)
