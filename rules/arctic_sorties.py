"""Additional Arctic and Sub-Arctic sorties under R16a 3.B.2.a."""

from rules.foundations import to_fraction
from rules.resources import provision_cost
from rules.weather import arctic_air_season


ARCTIC_TURNAROUND = "arctic_turnaround"
INELIGIBLE_TURNAROUND_TYPES = ("", "G", "N/A", "NONE", "UNKNOWN")


def turnaround_debit(row):
    if arctic_air_season(row.get("climate", ""), row.get("month")) != "extra_sortie":
        raise ValueError("The airbase needs a reviewed Arctic or Sub-Arctic summer climate.")
    loads = row["loads"]
    if not loads or any(not isinstance(load.get("code"), str) or load["code"] in INELIGIBLE_TURNAROUND_TYPES
                        or to_fraction(load.get("wings")) not in (to_fraction("1/2"), 1) for load in loads):
        raise ValueError("Select eligible aircraft for the additional sortie.")
    if row.get("payment") == "lp":
        return 1, to_fraction(0)
    if row.get("payment") == "gsp":
        return 0, provision_cost("air", loads)
    raise ValueError("Use one third of an LP or the matching GSPs for the extra sortie.")


def interception_count(entries, window, uid):
    return sum(any(shot.get("kind") == "interception" and shot.get("source") == uid
                   for shot in (entry["payload"].get("defense") or {}).get("shots", ()))
               for entry in entries if isinstance(entry.get("payload"), dict)
               and entry["payload"].get("window", ())[:2] == window[:2])


def cleared_turnarounds(entries, window):
    return {change["unit_id"] for entry in entries if entry["kind"] == ARCTIC_TURNAROUND
            and entry["payload"]["window"][:2] == window[:2] for change in entry["payload"]["counter_changes"]}


def summer_interceptions(view, site, uid):
    zone = view.map_definitions.get(site, {}).get("weather_zone", "")
    if arctic_air_season(zone, view.turn_state["month"]) != "extra_sortie":
        return None
    history = view.action_history
    entries = history["entries"][:history["cursor"]]
    window = view.movement_window()
    for index in range(len(entries) - 1, -1, -1):
        if uid in cleared_turnarounds(entries[index:index + 1], window):
            return interception_count(entries[index + 1:], window, uid), 1
    return interception_count(entries, window, uid), 2


def guided_aircraft_used(entries, window):
    from rules.air_quartermaster import AIR_QM_FIGHTERS

    spent = set()
    for entry in entries:
        row = entry.get("payload")
        if not isinstance(row, dict) or row.get("window", ())[:2] != window[:2]:
            continue
        if entry["kind"] == "movement_order":
            spent.update(row.get("launched", ()))
        elif entry["kind"] == AIR_QM_FIGHTERS:
            spent.update(row["flights"])
        elif entry["kind"] == ARCTIC_TURNAROUND:
            spent.difference_update(change["unit_id"] for change in row["counter_changes"])
    return spent
