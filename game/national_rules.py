"""Campaign evidence and history for national political and rail rules."""

from collections import defaultdict
from fractions import Fraction

from counters.counter_faces import identified_face
from game.action_history import append_event
from game.ground_special_effects import active_kind
from game.national_supply import reviewed_supply_rail_use
from game.rail_work import RailNetwork
from game.swedish_supply_data import HAPARANDA, TORNIO, TORNIO_RAIL_TYPE
from rules.foundations import to_fraction
from rules.movement import classify_campaign_movement
from rules.national_defection import FINNISH_NAMES
from rules.national_operations import (
    LENINGRAD_CORE, LENINGRAD_OUTCOME, NATIONAL_OPERATION_RULES, army_fuel_outcome,
    validate_national_operation_history, withdrawal_outcome,
)
from rules.national_politics import (
    SWEDISH_RAIL_CONCESSION, swedish_concession_state, swedish_dominance_status, swedish_transit_remaining,
)
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side, turn_label, unit_stacking_points
from rules.weather import hex_weather_status, parse_climate_zone_parts


_EAST_POLISH_HEXES = {("Map 8", "FB-OF", 8, 50), ("Map 8", "FB-PF", 7, 51), ("Map 8", "FB-PF", 8, 51)}
# Reviewed German Silesian line through Katowice and Bytom.
_WEST_POLISH_HEXES = {("Map 8", "FB-OF", 23, 40), ("Map 8", "FB-OF", 22, 40)}


def active_history(view):
    return view.action_history["entries"][:view.action_history["cursor"]]


def finnish_leader_defence_cev(view, recipient, side, definitions):
    """Finnish field command, R16a 17.C.3.x (p144 / PDF p146) and UICFB p2."""
    site = recipient["hex_key"]
    nearby = {site, *(key for key, _ in view.movement_neighbors(site, {}))}
    corps_sites, army_sites, leaders = set(), set(), {}
    for unit in view.units.values():
        position = unit["hex_key"]
        if position is None or unit.get("entrained") or unit.get("naval_cargo") or unit.get("mission"):
            continue
        definition = definitions.get(unit["type_id"], {})
        if (definition.get("review_status") != "Verified" or nationality_key(definition.get("nationality") or "") not in FINNISH_NAMES
                or view.campaign_unit_side(definition, unit) != side):
            continue
        if definition.get("counter_category") == "Commander":
            key = {"vassal:133:237880": "Mannerheim", "vassal:133:237881": "Siilasvuo"}.get(unit["type_id"])
            if not key:
                continue
            try:
                face = identified_face(unit, unit.get("face_assignment") or definition, view.counter_project_dir)
                value = to_fraction(definition.get("commander", {}).get(face, {}).get("defense_cev"))
            except ValueError:
                continue
            if value:
                leaders[key] = position, value
        else:
            kind = active_kind(definition, view.effective_unit_face(unit)) or ""
            if kind.endswith("Corps HQ"):
                corps_sites.add(position)
            elif kind.endswith("Army HQ"):
                army_sites.add(position)
    bonuses = {}
    if (commander := leaders.get("Siilasvuo")) and commander[0] in corps_sites & nearby:
        bonuses["Siilasvuo"] = commander[1]
    if (marshal := leaders.get("Mannerheim")) and marshal[0] in army_sites | corps_sites:
        trace = view.trace_registered_supply(recipient["unit_id"])
        if trace.found and marshal[0] in trace.loc_path:
            bonuses["Mannerheim"] = marshal[1]
    return bonuses


def _date(view):
    return {field: view.turn_state[field] for field in ("year", "month", "half")}


def german_ground_stack(view, site, *, motorised=False):
    definitions = view.load_unit_definitions_lookup()
    result = {}
    for uid, unit in view.units.items():
        if unit["hex_key"] != site:
            continue
        definition = definitions.get(unit["type_id"], {})
        if (nationality_key(definition.get("nationality") or "") != "germany"
                or definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit"
                or view.campaign_unit_side(definition) != "axis"):
            continue
        if motorised:
            classification = classify_campaign_movement(definition, unit, active_face=view.effective_unit_face(unit))
            if not (classification.get("value") or {}).get("is_motorised"):
                continue
        result[uid] = unit
    return result


def freezing_evidence(view, site):
    props = view.map_definitions.get(site, {})
    zone, _ = parse_climate_zone_parts(props.get("weather_zone", ""))
    if zone is None:
        return None, False
    states = [row["payload"]["after_turn"]["weather_state"]
              for row in active_history(view) if row["kind"] == "weather_roll"]
    if view.turn_state.get("weather_determined"):
        states.append(view.turn_state["weather_state"])
    return zone, any((hex_weather_status(props, state).get("value") or {}).get("temperature") == "F"
                     for state in states)


def leningrad_war_aims(view):
    return next((entry["payload"] for entry in active_history(view) if entry["kind"] == "national_operation"
                 and entry["payload"]["rule"] == "leningrad"), None)


def record_national_operation(view, rule, *, evidence, confirmed, army_group=None, breakthrough=False,
                              breakthrough_site=None, prior_freezing=False, city_hexes=(), manual_faces=None):
    if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
            or phasing_side(view.turn_state) != "axis" or not evidence.strip() or confirmed is not True):
        raise ValueError("Use the Axis Player Turn and confirm the rule's scope and source evidence.")
    gt, player, phase = view.movement_window()
    site = view.selected_hex_key
    if rule not in NATIONAL_OPERATION_RULES:
        raise ValueError("Choose a national operations rule.")
    row = {**_date(view), "rule": rule, "game_turn": gt, "player": player, "phase": phase,
           "evidence": evidence.strip(), "roll": None, "units": []}
    if rule == "leningrad":
        if phase != "initial_supply_and_events":
            raise ValueError("Review ownership at the start of the German Initial Phase.")
        sites = LENINGRAD_CORE | set(city_hexes) | {
            key for key, props in view.map_definitions.items()
            if ((props.get("settlement") or {}).get("name") or "").strip().casefold() == "leningrad"
        }
        if any(view.hexes.get(key, {}).get("owner_side") != "axis" for key in sites):
            raise ValueError("The recorded Leningrad hexes must all have Axis control.")
        row["sites"] = [list(key) for key in sorted(sites)]
    else:
        if phase not in ("movement_ground_and_air", "pursuit_movement") or site not in view.hexes:
            raise ValueError("Select an eligible German stack in a ground movement substep.")
        row["sites"] = [list(site)]
        row["units"] = sorted(german_ground_stack(view, site, motorised=rule == "army_fuel"))
        if not row["units"]:
            raise ValueError("The selected hex has no eligible verified German counters.")
        if rule == "withdrawal":
            zone, frozen = freezing_evidence(view, site)
            if not zone or not (frozen or prior_freezing is True):
                raise ValueError("Confirm the first Freezing turn in the selected stack's recorded climate zone.")
            row.update(zone=zone, prior_freezing=not frozen)
        elif row["year"] < 1942 or army_group not in ("Nord", "Mitte") or type(breakthrough) is not bool:
            raise ValueError("The fuel restriction applies to motorised Nord or Mitte units from January I 1942.")
        else:
            row.update(army_group=army_group, breakthrough=breakthrough)
            if breakthrough:
                if (breakthrough_site not in view.hexes or breakthrough_site == site
                        or breakthrough_site not in view.hex_distances((site,), 5)):
                    raise ValueError("Enter the confirmed Soviet breakthrough hex within five hexes of the stack.")
                row["sites"].append(list(breakthrough_site))
    validate_national_operation_history([*active_history(view), {"kind": "national_operation", "payload": row}])
    if rule == "withdrawal" or rule == "army_fuel" and breakthrough:
        row["roll"] = view.dice_service.roll("1D10", manual_faces=manual_faces, purpose=NATIONAL_OPERATION_RULES[rule])
    die = row["roll"]["value"] if row["roll"] else None
    if rule == "withdrawal":
        outcome = withdrawal_outcome(row["year"], row["month"], die)
    elif rule == "army_fuel":
        outcome = army_fuel_outcome(die)
    else:
        outcome = LENINGRAD_OUTCOME
    row["outcome"] = outcome
    append_event(view.action_history, "national_operation", row, f"{NATIONAL_OPERATION_RULES[rule]} · {outcome}")
    view.stack_changed.emit()
    view.history_changed.emit()
    return row


def national_movement_stop(view, uid):
    """Apply recorded absolute stops to ordinary voluntary ground movement."""
    gt, player, _ = view.movement_window()
    for entry in reversed(active_history(view)):
        if entry["kind"] != "national_operation":
            continue
        row = entry["payload"]
        if (row["game_turn"], row["player"]) != (gt, player) or uid not in row["units"]:
            continue
        if row["outcome"] in ("Hold position", army_fuel_outcome(None), army_fuel_outcome(10)):
            return row["outcome"]
    return ""


def german_transit_remaining(view):
    return swedish_transit_remaining(active_history(view), view.turn_state)


def norwegian_transit_origins(view):
    return [key for key, record in view.hexes.items()
            if record.get("owner_side") == "axis"
            and (view.map_definitions.get(key) or {}).get("surface") != "Water"
            and nationality_key(view.starting_nationality(key) or "") == "norway"]


def record_german_transit(view, origin, lp_thirds, sp, *, route_confirmed):
    if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
            or phasing_side(view.turn_state) != "axis"):
        raise ValueError("Record German transit during the Axis Player Turn.")
    if origin not in norwegian_transit_origins(view) or view.hexes.get(TORNIO, {}).get("owner_side") != "axis":
        raise ValueError("Choose an Axis departure hex in Norway and confirm Axis control of Tornio.")
    if view.hexes.get(HAPARANDA, {}).get("owner_side") != "neutral":
        raise ValueError("The Haparanda handoff needs neutral Swedish control.")
    rail = RailNetwork(view)
    if (TORNIO, TORNIO_RAIL_TYPE) not in rail.links.get(HAPARANDA, ()):
        raise ValueError("The reviewed Haparanda–Tornio railway is missing.")
    use = reviewed_supply_rail_use(rail, HAPARANDA, TORNIO, TORNIO_RAIL_TYPE)
    if use is None or use.movement or use.gauge != "broad":
        raise ValueError("The Tornio handoff needs an operating broad-gauge crossing.")
    payload = {**_date(view), "origin": origin, "destination": TORNIO,
               "lp_thirds": lp_thirds, "sp": str(sp), "route_confirmed": route_confirmed}
    description = (f"German transit to Tornio from {view.mapped_hex_reference(origin)} · "
                   f"{Fraction(lp_thirds, 3)} LP and {sp} troop SP")
    append_event(view.action_history, "swedish_transit", payload, description)
    view.history_changed.emit()


def current_swedish_dominance(view):
    review = next((row["payload"] for row in reversed(active_history(view)) if row["kind"] == "swedish_dominance"), None)
    return swedish_dominance_status(view.turn_state, review)


def current_swedish_concession(view):
    return swedish_concession_state(active_history(view))


def record_swedish_concession(view, capacity, load, *, capacity_evidence, route_evidence):
    if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
            or phasing_side(view.turn_state) != "axis"):
        raise ValueError("Record the Swedish rail concession during the Axis Player Turn.")
    payload = {**_date(view), "game_turn": view.turn_state["game_turn"], "capacity": str(capacity),
               "load": str(load), "capacity_evidence": capacity_evidence.strip(), "route_evidence": route_evidence.strip()}
    description = f"Swedish one-turn rail concession · {load} SP booked · {turn_label(view.turn_state)}"
    append_event(view.action_history, SWEDISH_RAIL_CONCESSION, payload, description)
    view.history_changed.emit()


def record_swedish_dominance(view, *, axis_invaded_ussr, soviet_surrender_by_deadline):
    if not view.board_records or view.history_blocked():
        raise ValueError("Open the campaign and finish active map tools first.")
    row = {**_date(view), "axis_invaded_ussr": axis_invaded_ussr,
           "soviet_surrender_by_deadline": soviet_surrender_by_deadline}
    status = swedish_dominance_status(view.turn_state, row)
    outcome = "ended" if status == "ended" else "continues"
    append_event(view.action_history, "swedish_dominance", row,
                 f"Axis domination of Sweden {outcome} · {turn_label(view.turn_state)}")
    view.history_changed.emit()


def record_axis_rail_boundary(view, site, position):
    if site not in view.hexes or view.history_blocked():
        raise ValueError("Select a playable campaign hex and finish active map tools first.")
    append_event(view.action_history, "axis_rail_boundary", {"site": site, "position": position},
                 f"Rail boundary · {view.mapped_hex_reference(site)} is {position} of the Inter-Polish line")
    view.history_changed.emit()


def axis_rail_garrison_check(view, side, definitions, rail, occupants=None):
    """Check only rail towns and cities subject to R16a 17.C.4.e.viii."""
    if side != "axis":
        return lambda key: ("", False)
    rulings = {tuple(row["payload"]["site"]): row["payload"]["position"]
               for row in active_history(view) if row["kind"] == "axis_rail_boundary"}
    if occupants is None:
        occupants = defaultdict(list)
        for unit in view.units.values():
            occupants[unit["hex_key"]].append(unit)
    cache = {}

    def evaluate(key):
        if key not in rail.links:
            return "", False
        props = view.map_definitions.get(key, {})
        nation = nationality_key(props.get("starting_nation") or "")
        position = rulings.get(key)
        if position is None:
            if key in _EAST_POLISH_HEXES or nation in ("soviet union", "ussr", "latvia", "lithuania", "estonia"):
                position = "east"
            elif nation == "poland" and key not in _WEST_POLISH_HEXES:
                position = "review"
        if position not in ("east", "review"):
            return "", False
        settlement = (props.get("settlement") or {}).get("type")
        reviewed = "Verified" in (props.get("review_status"), props.get("details_review_status"))
        if reviewed and settlement in (None, "None", "Point of Interest"):
            return "", False

        points = Fraction()
        unknown = False
        for unit in occupants.get(key, ()):
            definition = definitions.get(unit["type_id"], {})
            unit_side = view.campaign_unit_side(definition)
            if unit_side not in (None, "axis") or definition.get("counter_category") not in (None, "Ground unit"):
                continue
            result = unit_stacking_points(definition, active_face=view.effective_unit_face(unit))
            if unit_side != "axis" or result["status"] != "allowed":
                unknown = True
                continue
            value = result["value"]
            points += to_fraction(value["sp"] if isinstance(value, dict) else value)
        if points >= Fraction(1, 2):
            return "", False
        ref = view.mapped_hex_reference(key)
        if position == "review":
            return f"{ref}: Confirm this Polish rail hex's side of the 1939 Inter-Polish boundary.", False
        if not reviewed or settlement not in ("Town", "Large Town", "Small City", "Major City", "Great City"):
            return f"{ref}: Review the settlement to determine whether the Axis rail garrison rule applies.", False
        if unknown:
            return f"{ref}: Review the garrison's stacking points under R16a 17.C.4.e.viii.", False
        return f"{ref}: Axis supply needs a garrison of at least ½ SP at this eastern rail {settlement.lower()}.", True

    def check(key):
        if key not in cache:
            cache[key] = evaluate(key)
        return cache[key]

    return check
