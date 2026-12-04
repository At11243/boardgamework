"""Reviewed Game Turn sea ice, kept in campaign history separately from map terrain."""

from game.action_history import append_event
from maps.mapping_fields import inland_water, terrain_component_verified
from rules.movement import resolve_hex_terrain
from rules.sea_ice import FULL_ICE, ICE_CONDITIONS, ice_survives
from rules.weather import hex_weather_status

ICE_REVIEW_EVENTS = ("sea_ice_review", "sea_ice_thaw")


def ice_history(view):
    history = getattr(view, "action_history", {"entries": (), "cursor": 0})
    return history["entries"][:history["cursor"]]


def sea_ice_conditions(view, turn=None):
    if turn is None:
        turn = view.turn_state["game_turn"]
    return _conditions(ice_history(view), turn)


def last_ice_conditions(view):
    return _conditions(ice_history(view), None)


def regional_conditions(row):
    return {tuple(site["site"]): site["condition"] if row["direction"] == "advance" else "open"
            for marker in row["markers"] for site in marker["sites"]}


def _conditions(entries, turn):
    conditions = {}
    for entry in entries:
        if entry["kind"] in ICE_REVIEW_EVENTS:
            row = entry["payload"]
            if turn is None or row["game_turn"] == turn:
                conditions[tuple(row["site"])] = row["condition"]
        elif entry["kind"] == "regional_ice_apply":
            row = entry["payload"]
            if turn is None or row["game_turn"] <= turn:
                conditions.update(regional_conditions(row))
    return conditions


def frozen_lake(view, site, weather_state=None):
    props = view.map_definitions.get(site, {})
    if not terrain_component_verified(props) or not inland_water(props):
        return False
    if weather_state is None:
        weather_state = view.turn_state["weather_state"]
    weather = hex_weather_status(props, weather_state, allow_pending_subzone=True).get("value") or {}
    return resolve_hex_terrain(props, frozen_tier=weather.get("frozen_tier") or 0) == "Frozen Lake"


def lake_exit_recovery(view, uid):
    turn = view.turn_state["game_turn"]
    weather = {turn: view.turn_state["weather_state"]}
    for entry in reversed(ice_history(view)):
        if entry["kind"] == "weather_roll":
            row = entry["payload"]
            weather[row["after_turn"]["game_turn"] - 1] = row["before_turn"]["weather_state"]
            continue
        if entry["kind"] in ("move", "stack_move"):
            changes = (entry,) if entry["kind"] == "move" else entry["payload"]["counter_changes"]
            change = next((item for item in changes if item["unit_id"] == uid), None)
            when = ((change or {}).get("after") or {}).get("ground_movement", {}).get("window", [0])[0]
        elif entry["kind"] in ("combat_advance", "combat_retreat", "combat_decisive", "combat_stavka"):
            from game.action_history import counter_changes

            row = entry["payload"]
            when = row["before_turn"]["game_turn"]
            change = next((item for item in counter_changes(entry) if item["unit_id"] == uid), None)
        else:
            continue
        if change and when in (turn, turn - 1) and when in weather and change["after"]:
            if (frozen_lake(view, change["before"]["hex_key"], weather[when])
                    and not frozen_lake(view, change["after"]["hex_key"], weather[when])):
                return True
    return False


def ice_exit_recovery(view, uid):
    """A forced ground evacuation requires the following full Game Turn off ice."""
    turn = view.turn_state["game_turn"]
    conditions = {}
    for entry in reversed(ice_history(view)):
        kind = entry["kind"]
        if kind == "move" and entry.get("unit_id") == uid:
            change = entry
            when = entry["after"].get("ground_movement", {}).get("window", [0])[0]
        elif kind in ("combat_retreat", "combat_decisive"):
            row = entry["payload"]
            when = row["before_turn"]["game_turn"]
            change = next((item for item in row["counter_changes"] if item["unit_id"] == uid), None)
        else:
            continue
        if not when:
            continue
        if when < turn - 1:
            break
        if not change or not change["after"]:
            continue
        if when not in conditions:
            conditions[when] = sea_ice_conditions(view, when)
        ice = conditions[when]
        if ice.get(change["before"]["hex_key"]) in FULL_ICE and ice.get(change["after"]["hex_key"]) not in FULL_ICE:
            return True
    return False


def reviewed_surface(view, site):
    props = view.map_definitions.get(site, {})
    return props.get("surface") if terrain_component_verified(props) else None


def ground_on_ice(view, sites, *, side=None):
    definitions = view.load_unit_definitions_lookup()
    return [unit for unit in view.units.values() if unit["hex_key"] in sites
            and (definition := definitions.get(unit["type_id"], {})).get("counter_category") == "Ground unit"
            and (side is None or view.campaign_unit_side(definition) == side)]


def resolve_stranded_ice(view, units):
    window = view.movement_window()
    checked = {row["unit_id"] for entry in ice_history(view) if entry["kind"] == "sea_ice_survival"
               and entry["payload"]["window"] == window for row in entry["payload"]["checks"]}
    units = [unit for unit in units if unit["unit_id"] not in checked]
    if not units:
        return
    rows, losses = [], []
    for unit in units:
        uid = unit["unit_id"]
        roll = view.dice_service.roll("1D10", purpose=f"Sea-ice survival for {unit['name']}")
        survived = ice_survives(roll["value"])
        rows.append({"unit_id": uid, "site": list(unit["hex_key"]), "roll": roll, "survived": survived})
        if not survived:
            losses.append({"unit_id": uid, "before": unit, "after": None})
    append_event(view.action_history, "sea_ice_survival", {
        "window": window, "checks": rows, "counter_changes": losses,
        "ruling": "R16a 3.B.5.b.v.3, printed p17 / PDF p19 and C16 p11",
    }, f"Sea ice survival · {len(units) - len(losses)} survived · {len(losses)} eliminated")
    view.apply_combat_counter_snapshots(losses, "after", {})
    view.stack_changed.emit()
    view.history_changed.emit()


def record_sea_ice(view, site, condition, ruling):
    if view.history_blocked() or not view.board_records:
        raise ValueError("Finish the active map action before recording sea ice.")
    surface = reviewed_surface(view, site)
    props = view.map_definitions.get(site, {})
    if inland_water(props):
        raise ValueError("Inland lake ice follows the climate zone's freeze and thaw rolls.")
    choices = ICE_CONDITIONS.get(surface, {})
    if condition not in choices:
        raise ValueError("Review a verified water or mixed coastal hex before recording its sea ice.")
    new_site = view.movement_hex_record(site) if site not in view.hexes else None
    thaw = condition == "open" and last_ice_conditions(view).get(site) in FULL_ICE
    losses = [{"unit_id": unit["unit_id"], "before": unit, "after": None}
              for unit in ground_on_ice(view, {site})] if thaw else []
    row = {"site": list(site), "game_turn": view.turn_state["game_turn"], "condition": condition,
           "surface": surface, "ruling": ruling.strip()}
    description = f"{view.mapped_hex_reference(site)} · {choices[condition]}"
    if losses:
        row.update(window=view.movement_window(), counter_changes=losses)
        append_event(view.action_history, "sea_ice_thaw", row, f"{description} · {len(losses)} eliminated by thaw")
        view.apply_combat_counter_snapshots(losses, "after", {})
        view.stack_changed.emit()
    else:
        append_event(view.action_history, "sea_ice_review", row, description)
    if new_site is not None:
        view.hexes[site] = new_site
    view.movement_range_signature = None
    view.refresh_movement_range()
    view.history_changed.emit()
