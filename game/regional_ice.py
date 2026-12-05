"""Record regional markers from reviewed W/S sea-ice lines (R16a 3.B.5)."""

from rules.sea_ice import (FULL_ICE, REGIONAL_ICE_NAMES, seasonal_ice_allowance,
                           seasonal_ice_dice, seasonal_ice_eligibility)
from rules.weather import hex_weather_status, parse_climate_zone_parts
from maps.mapping_fields import inland_water

ROLL = "regional_ice_roll"
APPLY = "regional_ice_apply"


def regional_entries(view):
    history = view.action_history
    return [entry for entry in history["entries"][:history["cursor"]] if entry["kind"] in (ROLL, APPLY)]


def regional_markers(entries, turn=None):
    active = {region: {} for region in REGIONAL_ICE_NAMES}
    for entry in entries:
        if entry["kind"] != APPLY:
            continue
        row = entry["payload"]
        if turn is not None and row["game_turn"] > turn:
            continue
        for marker in row["markers"]:
            if row["direction"] == "advance":
                active[row["region"]][marker["name"]] = marker
            else:
                active[row["region"]].pop(marker["name"], None)
    return active


def pending_regional_rolls(entries, turn):
    applied = {entry["payload"]["roll_id"] for entry in entries if entry["kind"] == APPLY}
    return {row["region"]: row for entry in entries if entry["kind"] == ROLL
            if (row := entry["payload"])["game_turn"] == turn and row["roll"]["roll_id"] not in applied}


def season(region, year, month):
    return year if month >= (10 if region == "arctic" else 11) else year - 1


def local_boundary_weather(turn, climate):
    # R16a 3.A.7–8.a (printed p14 / PDF p16) and 3.B.5.c–d (printed p17 / PDF p19).
    result = hex_weather_status({"weather_zone": climate}, turn["weather_state"])
    if result["status"] != "allowed":
        raise ValueError(result["explanation"])
    weather = result["value"]
    return {key: weather[key] for key in ("subzone", "temperature", "snow")}


def regional_timing(entries, turn, region, direction, climate, arctic_entry_confirmed, *,
                    boundary_weather=None, arctic_entry=None):
    if not turn["at_game_turn_start"] or not turn["weather_determined"]:
        raise ValueError("Resolve regional sea ice after the Game Turn weather roll, before the first Player Turn.")
    prior = [entry["payload"] for entry in entries if entry["kind"] == ROLL and entry["payload"]["region"] == region]
    if any(row["game_turn"] == turn["game_turn"] for row in prior):
        raise ValueError("This region already has its sea ice roll for the Game Turn.")
    this_season = season(region, turn["year"], turn["month"])
    directions = {row["direction"] for row in prior if row["season"] == this_season}
    zone, _ = parse_climate_zone_parts(climate)
    weather = turn["weather_state"]["zones"].get(zone, {})
    # Older rolls replay the parent-zone check used when they were recorded.
    if boundary_weather is not None:
        if region != "arctic" or boundary_weather != local_boundary_weather(turn, climate):
            raise ValueError("Recorded Arctic boundary weather must match the turn's local weather.")
        weather = boundary_weather
    seasonal_ice_eligibility(region, direction, turn["month"], turn["half"], weather,
                             previously_advanced="advance" in directions, previously_retreated="retreat" in directions,
                             arctic_entry_confirmed=arctic_entry_confirmed, arctic_entry=arctic_entry)
    if direction == "retreat" and not regional_markers(entries).get(region):
        raise ValueError("This region has no recorded sea ice markers to remove.")
    return this_season


def roll_regional_ice(view, region, direction, climate, ruling, *, arctic_entry=None,
                      arctic_entry_confirmed=False, manual_faces=None):
    from game.action_history import append_event

    if not view.board_records or view.history_blocked() or not ruling.strip():
        raise ValueError("Finish the active action and record the source for the printed sea ice boundary.")
    turn = view.turn_state
    if region == "arctic" and direction == "advance" and arctic_entry not in ("on_map", "off_map"):
        raise ValueError("Choose the reviewed Arctic advance boundary.")
    boundary_weather = local_boundary_weather(turn, climate) if region == "arctic" and turn["weather_determined"] else None
    this_season = regional_timing(regional_entries(view), turn, region, direction, climate, arctic_entry_confirmed,
                                  boundary_weather=boundary_weather, arctic_entry=arctic_entry)
    roll = view.dice_service.roll(seasonal_ice_dice(region), manual_faces=manual_faces,
                                 purpose=f"{REGIONAL_ICE_NAMES[region]} sea ice {direction}")
    count, unit = seasonal_ice_allowance(region, direction, turn["month"], roll["value"])
    row = {"region": region, "direction": direction, "climate": climate.strip().upper(), "season": this_season,
           "game_turn": turn["game_turn"], "turn": turn, "roll": roll, "allowance": count, "unit": unit,
           "arctic_entry_confirmed": arctic_entry_confirmed, "ruling": ruling.strip()}
    if boundary_weather is not None:
        row["boundary_weather"] = boundary_weather
    if arctic_entry is not None:
        row["arctic_entry"] = arctic_entry
    append_event(view.action_history, ROLL, row, f"{REGIONAL_ICE_NAMES[region]} sea ice {direction} · {count} {unit}")
    view.history_changed.emit()
    return row


def review_regional_markers(view, region, markers, ruling, *, remainder_reason=""):
    from game.action_history import append_event
    from game.sea_ice import ground_on_ice, reviewed_surface, sea_ice_conditions

    turn = view.turn_state
    if not view.board_records or view.history_blocked() or not turn["at_game_turn_start"] or not ruling.strip():
        raise ValueError("Record the reviewed marker front before starting the first Player Turn.")
    entries = regional_entries(view)
    roll = pending_regional_rolls(entries, turn["game_turn"]).get(region)
    if roll is None:
        raise ValueError("Record the region's sea ice roll first.")
    active = regional_markers(entries)
    members = {tuple(site["site"]) for group in active.values() for marker in group.values() for site in marker["sites"]}
    updates = []
    if roll["direction"] == "retreat":
        for name in markers:
            if name not in active[region]:
                raise ValueError(f"{name} is not an active sea ice marker in this region.")
            updates.append(active[region][name])
    else:
        for name, band, sites in markers:
            if name in active[region]:
                raise ValueError(f"Marker {name} is already on the map.")
            states = []
            for raw_site, condition in sites:
                site = view.canonical_hex_key(raw_site)
                surface = reviewed_surface(view, site)
                if site in members or surface not in ("Water", "Mixed land/water") or inland_water(view.map_definitions.get(site, {})):
                    raise ValueError("Each marker needs distinct, verified coastal or sea hexes.")
                if condition not in (('full', 'edge') if surface == "Water" else ('coastal',)):
                    raise ValueError("Use full or edge for water hexes and coastal for mixed land/water hexes.")
                members.add(site)
                states.append({"site": list(site), "condition": condition, "surface": surface})
            updates.append({"name": name, "band": band, "sites": states})
    current_ice = sea_ice_conditions(view)
    thawed = {site for marker in updates for row in marker["sites"] if (site := tuple(row["site"]))
              and roll["direction"] == "retreat" and current_ice.get(site) in FULL_ICE}
    losses = [{"unit_id": unit["unit_id"], "before": unit, "after": None} for unit in ground_on_ice(view, thawed)]
    row = {"region": region, "direction": roll["direction"], "game_turn": turn["game_turn"],
           "roll_id": roll["roll"]["roll_id"], "allowance": roll["allowance"], "unit": roll["unit"],
           "markers": updates, "ruling": ruling.strip(), "remainder_reason": remainder_reason.strip(),
           "counter_changes": losses}
    new_sites = [tuple(site["site"]) for marker in updates for site in marker["sites"] if tuple(site["site"]) not in view.hexes]
    records = {site: view.movement_hex_record(site) for site in new_sites}
    append_event(view.action_history, APPLY, row, f"{REGIONAL_ICE_NAMES[region]} ice {roll['direction']} · {len(updates)} markers")
    view.hexes.update(records)
    view.apply_combat_counter_snapshots(losses, "after", {})
    view.movement_range_signature = None
    view.turn_changed.emit()
    view.stack_changed.emit()
    view.history_changed.emit()
    return row
