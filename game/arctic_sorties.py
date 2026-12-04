"""Turn around aircraft that have flown their first summer sortie."""

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from rules.arctic_sorties import (
    ARCTIC_TURNAROUND, INELIGIBLE_TURNAROUND_TYPES, cleared_turnarounds, interception_count, turnaround_debit,
)
from rules.air_operations import aircraft_wing_size
from rules.sides import nationality_key


def turnaround_candidates(view):
    from game.air_transfer import AirMission
    from game.movement_sequence import reviewed_launches
    from rules.weather import arctic_air_season

    site, window = view.selected_hex_key, view.movement_window()
    props = view.map_definitions.get(site, {})
    if arctic_air_season(props.get("weather_zone", ""), view.turn_state["month"]) != "extra_sortie":
        return {}
    history = view.action_history
    entries = history["entries"][:history["cursor"]]
    prior = cleared_turnarounds(entries, window)
    reviewed = reviewed_launches(view)
    definitions = view.load_unit_definitions_lookup()
    candidates = {}
    for uid, unit in view.units.items():
        base = unit.get("air_base") or {}
        if (uid in prior or unit["hex_key"] != site or base.get("kind") != "airbase"
                or tuple(base.get("hex_key") or ()) != site or unit.get("mission")):
            continue
        interceptions = interception_count(entries, window, uid)
        last = unit.get("last_air_mission") or {}
        if last.get("kind") == "transfer" and last.get("player_turn") == window[:2]:
            continue
        flown = (last.get("player_turn") == window[:2] and last.get("kind") != "interception") or uid in reviewed
        if int(flown) + interceptions != 1:
            continue
        definition = definitions.get(unit["type_id"], {})
        side = view.campaign_unit_side(definition)
        if side not in ("axis", "allied") or not AirMission(view).can_land(site, side):
            continue
        face = view.effective_unit_face(unit)
        code = (definition.get("aircraft", {}).get(face, {}).get("aircraft_type_code") or "").strip().upper()
        wings = aircraft_wing_size(definition, face)
        if code not in INELIGIBLE_TURNAROUND_TYPES and wings:
            candidates[uid] = (side, nationality_key(definition["nationality"]), code, str(wings))
    return candidates


def record_turnaround(view, selection, *, payment, ruling):
    from game.air_defense import AIR_DEFENSE_WINDOWS

    site, window = view.selected_hex_key, view.movement_window()
    candidates = turnaround_candidates(view)
    if (view.history_blocked() or window[2] not in AIR_DEFENSE_WINDOWS or not ruling.strip()
            or not selection or len(set(selection)) != len(selection) or not set(selection) <= candidates.keys()):
        raise ValueError("Choose surviving aircraft turned around at their summer airbase after one completed sortie.")
    side, nation = candidates[selection[0]][:2]
    if any(candidates[uid][:2] != (side, nation) for uid in selection):
        raise ValueError("Fund one nation's aircraft on its common stockpile.")
    loads, changes = [], []
    for uid in selection:
        old = view.units[uid]
        after = dict(old)
        after.pop("last_air_mission", None)
        code, wings = candidates[uid][2:]
        loads.append({"code": code, "wings": wings})
        changes.append({"unit_id": uid, "before": old, "after": after})
    row = {"site": list(site), "window": window, "side": side, "nation": nation, "payment": payment,
           "month": view.turn_state["month"], "climate": view.map_definitions[site]["weather_zone"],
           "loads": loads, "counter_changes": changes, "ruling": ruling.strip()}
    lp, gsp = turnaround_debit(row)
    pictures = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir) for change in changes}
    append_event(view.action_history, ARCTIC_TURNAROUND, row,
                 f"Arctic turnaround · {len(selection)} aircraft · {lp}/3 LP, {gsp} GSP")
    view.apply_combat_counter_snapshots(changes, "after", pictures)
    view.history_changed.emit()
    return row
