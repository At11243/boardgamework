"""Combat reviews shared by Turn Sequence, support and the result workflows."""
from secrets import choice
from uuid import uuid4

from game.action_history import append_event
from game.naval_gunfire import recorded_naval_support
from rules.combat_sequence import CARPET, COMBAT_ORDER, DECLARE, ISOLATION, RESOLVE, SUPPORT, combat_orders, validate_combat_order
from rules.foundations import to_fraction
from rules.movement_sequence import opposite
from rules.turn_sequence import pending_ground_attacks


def orders(view):
    history = view.action_history
    return combat_orders(history["entries"][:history["cursor"]], view.turn_state)


def attack_for(view, attack_id):
    attack = next((item for item in pending_ground_attacks(view.turn_state) if item["attack_id"] == attack_id), None)
    if not attack:
        raise ValueError("Select a pending declared ground attack.")
    return attack


def participants(view, attack, side, phasing):
    if side == phasing:
        return [uid for uid in attack["attacker_ids"] if uid in view.units]
    site = tuple(attack["target_hex"])
    withdrawn = view.recorded_retreat_ids(site, include_river=True)
    definitions = view.load_unit_definitions_lookup()
    return sorted(uid for uid, unit in view.units.items() if unit["hex_key"] == site and uid not in withdrawn
                  and uid not in attack["attacker_ids"]
                  and (definition := definitions.get(unit["type_id"], {})).get("counter_category") == "Ground unit"
                  and view.campaign_unit_side(definition) == side)


def isolation_subjects(view, attack, side, phasing):
    ids = participants(view, attack, side, phasing)
    sites = ({tuple(view.units[uid]["hex_key"]) for uid in ids if view.units[uid]["hex_key"] is not None}
             if side == phasing else {tuple(attack["target_hex"])})
    return {**{f"unit:{uid}": view.units[uid]["name"] for uid in ids},
            **{f"hex:{view.mapped_hex_reference(site)}": view.mapped_hex_reference(site) for site in sorted(sites)}}


def verified_replacement_routes(view, attack, side, phasing, subjects):
    """Find positive Continental LOS evidence without assigning supply or isolation."""
    routes = {}
    for uid in participants(view, attack, side, phasing):
        key = f"unit:{uid}"
        if key not in subjects:
            continue
        trace = view.trace_registered_supply(uid, route_kind="los")
        if trace.los_path:
            routes[key] = [list(site) for site in trace.los_path]
    return routes


def prepared_ngs(view, attack):
    target = tuple(attack["target_hex"])
    state = orders(view)
    candidates = [row for side in state.sides for row in recorded_naval_support(view, target, side)]
    history = view.action_history
    return {entry["action_id"]: entry["payload"] for entry in history["entries"][:history["cursor"]]
            if entry["kind"] == "naval_gunfire" and entry["payload"] in candidates}


def applied_ngs(view, attack, side):
    state = orders(view)
    if state is None:
        return recorded_naval_support(view, tuple(attack["target_hex"]), side)
    reviewed = state.ngs.get(attack["attack_id"], {}).get("findings", {})
    return [row for mid, row in prepared_ngs(view, attack).items() if reviewed.get(mid) == "Apply" and row["side"] == side]


def record_order(view, operation, side, **fields):
    state = orders(view)
    if state is None or view.history_blocked():
        raise ValueError("Open a guided Combat window and finish any active map action first.")
    if operation in ("supply", "declare", "isolation", "ngs"):
        attack = attack_for(view, fields.get("attack_id"))
    if operation == "supply":
        fields["findings"] = {uid: view.ground_supply_status(view.units[uid]) or "Unknown"
                              for uid in participants(view, attack, side, state.phasing)}
    elif operation == "isolation":
        if set(fields.get("findings", {})) != set(isolation_subjects(view, attack, side, state.phasing)):
            raise ValueError("Review every participating unit and battle hex for this side.")
    elif operation == "ngs" and set(fields.get("findings", {})) != set(prepared_ngs(view, attack)):
        raise ValueError("Review every eligible naval gunnery mission for this attack.")
    elif operation == "grounded":
        from game.carpet_bombing import CarpetBombing
        from game.close_air_support import CloseAirSupport

        miss = state.require_resolution(fields.get("mission"), side)
        model = CarpetBombing(view) if miss["mission_kind"] == "carpet" else CloseAirSupport(view)
        target = tuple(attack_for(view, miss["attack_id"])["target_hex"]) if miss["mission_kind"] == "cas" else None
        if target is None or not model.winter_cas_issue(target, miss["defense"]):
            for uid in miss["loads"]:
                try:
                    model.ready_aircraft(uid, target=target)
                except ValueError:
                    continue
                raise ValueError("The declared mission cannot be set aside while any of its aircraft can still fly.")
    elif operation == "coin":
        fields.setdefault("face", choice(("heads", "tails")))
    row = validate_combat_order({"operation": operation, "side": side, "window": view.movement_window(), **fields})
    if operation == "declare" and row["mission_kind"] == "cas":
        from game.air_transfer import polar_night
        from game.close_air_support import CloseAirSupport

        target = tuple(attack["target_hex"])
        if polar_night(view, target):
            model = CloseAirSupport(view)
            if issue := model.winter_cas_issue(target, row["defense"]):
                raise ValueError(issue)
            for uid in row["loads"]:
                model.ready_aircraft(uid, target=target)
    for key, route in row.get("los_paths", {}).items():
        counter = view.units.get(key[5:], {})
        if tuple(route[-1]) != counter.get("hex_key"):
            raise ValueError("The verified replacement route must end at the participating counter.")
    state.apply(row)
    detail = view.mapped_hex_reference(tuple(attack["target_hex"])) if row.get("attack_id") else side.title()
    append_event(view.action_history, COMBAT_ORDER, row, f"Combat {operation} · {detail}")
    view.history_changed.emit()
    return row


def require_step_complete(view):
    state = orders(view)
    attacks = pending_ground_attacks(view.turn_state)
    if state is None or not attacks:
        return
    phase = view.movement_window()[2]
    if phase == DECLARE:
        for attack in attacks:
            findings = {uid: view.ground_supply_status(view.units[uid]) or "Unknown"
                        for uid in participants(view, attack, state.phasing, state.phasing)}
            if state.supply.get(attack["attack_id"], {}).get("findings") != findings:
                raise ValueError("Confirm the final Offensive Supply decision for every declared attack in Combat Orders.")
    elif phase == SUPPORT and (len(state.sealed) != 2 or set(state.missions) != state.finished):
        raise ValueError("Complete both air declarations, launch and resolve all missions in Combat Orders.")
    elif phase == ISOLATION:
        for attack in attacks:
            for side in state.sides:
                findings = state.isolation.get((attack["attack_id"], side), {}).get("findings", {})
                if (not state.isolation.get((attack["attack_id"], side))
                        or set(findings) != set(isolation_subjects(view, attack, side, state.phasing))):
                    raise ValueError("Record both sides' replacement isolation for every attack in Combat Orders.")


def require_attack_resolution(view, attack_id):
    state = orders(view)
    if state is None or view.movement_window()[2] != RESOLVE:
        return
    attack = attack_for(view, attack_id)
    prepared = prepared_ngs(view, attack)
    if prepared and set(state.ngs.get(attack_id, {}).get("findings", {})) != set(prepared):
        raise ValueError("Review prepared naval gunnery for this attack in Combat Orders before applying the result.")


def stage_air_mission(model, attack_id, side, loads, *, kind="cas", terrain_multiplier="1", ruling, defense=None):
    from game.cas_defense import CASDefense
    from rules.combat_sequence import mission_reservations

    view = model.view
    target = tuple(attack_for(view, attack_id)["target_hex"])
    units = []
    for uid, value in loads.items():
        unit, allegiance, rating = model.rating(uid, target)
        if allegiance != side or not 0 < to_fraction(value) <= to_fraction(rating["ceiling"]):
            raise ValueError("Commit factors within each participating aircraft's mission limits.")
        units.append(unit)
    if kind == "carpet":
        if orders(view).phasing != side or side != "allied":
            raise ValueError("Carpet bombing supports the phasing Western Allied ground attack.")
        model.require_wings(units)
    defense = defense or {"interceptions": {}, "aa": 0, "aa_drm": 0, "intercept_drm": 0, "return_fire": False, "return_drm": 0}
    CASDefense(model, target, side, units, [], defense, attack=attack_for(view, attack_id),
               label="Carpet bombing" if kind == "carpet" else "CAS")
    state = orders(view)
    reservations = mission_reservations({"loads": loads, "side": side, "defense": defense})
    for order in state.missions.values():
        reservations.update(mission_reservations(order))
    by_base = {}
    for uid, allegiance in reservations.items():
        by_base.setdefault((view.units[uid]["hex_key"], allegiance), []).append(uid)
    for (base, allegiance), ids in by_base.items():
        model.check_launch_capacity(base, allegiance, ids)
    return record_order(view, "declare", side, mission=uuid4().hex, mission_kind=kind, attack_id=attack_id,
                        ruling=ruling, loads={uid: str(to_fraction(value)) for uid, value in loads.items()},
                        terrain_multiplier=str(to_fraction(terrain_multiplier)) if side == orders(view).phasing and kind == "cas" else "1",
                        defense=defense)


def authorize_air_result(view, mission_id, attack_id, side, loads, defense, terrain, *, kind="cas"):
    state = orders(view)
    if state is None:
        return {}
    declared = state.require_resolution(mission_id, state.phasing)
    if (declared["mission_kind"] != kind or declared["attack_id"] != attack_id or declared["side"] != side
            or declared["loads"] != {uid: str(to_fraction(value)) for uid, value in loads.items()}
            or declared["defense"] != defense or to_fraction(declared["terrain_multiplier"]) != to_fraction(terrain)):
        raise ValueError("Use the committed flight and defenses from Combat Orders.")
    return {"combat_mission": mission_id}


def carpet_results(view):
    history = view.action_history
    return [entry["payload"] for entry in history["entries"][:history["cursor"]]
            if entry["kind"] == CARPET and entry["payload"]["window"][:2] == view.movement_window()[:2]]
