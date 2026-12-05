"""Live Movement timing and recorded player orders."""
from secrets import choice
from uuid import uuid4

from game.action_history import append_event
from rules.movement_sequence import (AIR, NAVAL, ORDER, PURSUIT, RAIDS, SPOTTING, SIDES, ground_bombing_order,
                                     movement_orders, opposite, validate_order)


def orders(view):
    history = view.action_history
    return movement_orders(history["entries"][:history["cursor"]], view.turn_state)


def record_order(view, operation, side, **fields):
    state = orders(view)
    if state is None or view.history_blocked():
        raise ValueError("Open a guided Movement window and finish any active map action first.")
    if state.pending_naval_raid():
        raise ValueError("Finish the declared naval attack before taking other Movement Orders.")
    if operation == "finish" and state.naval:
        from game.naval_task_groups import NavalTaskGroups
        from game.submarine_patrol import mandatory_convoy_checks

        groups = NavalTaskGroups(view)
        if groups.engagements():
            raise ValueError("Resolve the active naval transit before handing over.")
        if groups.pending_convoy_screens():
            raise ValueError("Record the screened convoy's scattering losses before handing over.")
        if any(mandatory_convoy_checks(view, uid) for uid in groups.states() if groups.group_side(uid) == side):
            raise ValueError("Resolve mandatory convoy submarine detection before handing over.")
        from rules.naval_task_groups import naval_segment

        segment = naval_segment(view.movement_window())
        waiting = [row["name"] for uid, row in groups.states().items() if not row["port"] and row["members"]
                   and row["segment"] != segment and groups.group_side(uid) == side]
        if waiting:
            raise ValueError("Sail, return to port, or record Hold Station for " + ", ".join(waiting) + " before handing over.")
        fields["naval_station_reviewed"] = True
    if operation == "declare":
        fields.setdefault("mission", uuid4().hex)
        if state.phase == RAIDS:
            from game.airbase_strike import AirbaseStrike

            raid = AirbaseStrike(view)
            target = view.canonical_hex_key(tuple(fields["target"]))
            if issue := raid.winter_order_issue(target, fields.get("night_region")):
                raise ValueError(issue)
            for uid in fields["aircraft"]:
                raid.ready_aircraft(uid, target=target)
        if state.phase == AIR:
            from game.air_transfer import AirMission, AirTransfer

            if fields["kind"] == "air_transfer":
                transfer = AirTransfer(view)
                gliders = [uid for uid in fields["aircraft"] if towed_glider(view, uid, "air_transfer")]
                tugs = [uid for uid in fields["aircraft"] if uid not in gliders]
                if (len(tugs) != 1 or len(gliders) > 1
                        or transfer.launch_limit(tugs[0])[1] != side):
                    raise ValueError("Declare one ready aircraft or a ready Type T and its glider.")
                if gliders:
                    transfer.tow(tugs[0], gliders[0])
            else:
                model = AirMission(view)
                target = None
                if ground_bombing_order(fields["kind"]):
                    target = view.canonical_hex_key(tuple(fields["target"]))
                    if issue := model.winter_order_issue(target, fields.get("night_region")):
                        raise ValueError(issue)
                for uid in fields["aircraft"]:
                    if model.ready_aircraft(uid, towed=towed_glider(view, uid, fields["kind"]), target=target)[1] != side:
                        raise ValueError("Declare only your own ready aircraft.")
    if operation == "naval_raid":
        fields.setdefault("mission", uuid4().hex)
    if operation == "review":
        if state.air and not fields.get("flew"):
            mission = state.require_resolution(fields.get("mission"))
            grounded = grounded_aircraft(view, state, mission)
            if set(grounded) != set(mission["aircraft"]):
                raise ValueError("A declared sortie must fly while its aircraft and launch base remain available (R16a 8.B.1).")
            fields["grounded_aircraft"] = grounded
        fields["launched"] = []
        if fields.get("flew"):
            if state.air:
                mission = state.require_resolution(fields.get("mission"))
                if (state.phase == RAIDS or ground_bombing_order(mission["kind"])) and grounded_aircraft(view, state, mission):
                    raise ValueError("Resolve the eligible aircraft or record the grounded sortie in Movement Orders.")
                sortie(view, side, mission["kind"], mission["aircraft"], mission["target"])
                fields["launched"] = mission["aircraft"]
            elif state.naval:
                from game.infrastructure_strike import InfrastructureStrike

                model = InfrastructureStrike(view, "port")
                for uid in fields.get("aircraft", []):
                    if model.ready_aircraft(uid, naval=True)[1] != side:
                        raise ValueError("Only your own available Naval Cooperation aircraft can fly.")
                fields["launched"] = fields.get("aircraft", [])
    if operation == "coin":
        fields.setdefault("face", choice(("heads", "tails")))
    row = validate_order({"window": view.movement_window(), "side": side, "operation": operation, **fields},
                         view.canonical_hex_key, view.hexes)
    state.apply(row)
    phase = "Pursuit" if state.phase == PURSUIT else "Movement"
    label = f"{side.title()} · {phase} {operation}"
    if operation == "coin":
        label += f" · {state.coin['winner'].title()} flies first ({row['face']})"
    elif operation == "declare":
        label += f" · {row['kind']} at {view.mapped_hex_reference(tuple(row['target']))}"
    elif operation == "naval_raid":
        label = f"{side.title()} · Naval attack declaration · {row['zone']} · {len(row['forces'])} forces"
    append_event(view.action_history, ORDER, row, label)
    view.history_changed.emit()
    return row


def towed_glider(view, uid, kind):
    if kind not in ("airborne_drop", "air_transfer") or uid not in view.units:
        return False
    unit = view.units[uid]
    definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
    return (definition.get("aircraft", {}).get(view.effective_unit_face(unit), {})
            .get("aircraft_type_code") == "G")


def grounded_aircraft(view, state, mission):
    from game.air_transfer import AirMission, AirTransfer
    from game.airbase_strike import AirbaseStrike

    model = (AirbaseStrike(view) if state.phase == RAIDS else AirTransfer(view) if mission["kind"] == "air_transfer"
             else AirMission(view))
    target = tuple(mission["target"]) if state.phase == RAIDS or ground_bombing_order(mission["kind"]) else None
    winter_order_issue = model.winter_order_issue(target, mission.get("night_region")) if target is not None else ""
    reasons = {}
    for uid in mission["aircraft"]:
        unit = view.units.get(uid)
        if not unit:
            reasons[uid] = "Aircraft lost"
        elif restricted_base(state, tuple(unit["hex_key"] or ())):
            reasons[uid] = "Departure airbase under attack"
        else:
            try:
                model.ready_aircraft(uid, towed=towed_glider(view, uid, mission["kind"]), target=target)
                if winter_order_issue:
                    reasons[uid] = winter_order_issue
            except ValueError as error:
                reasons[uid] = str(error)
    return reasons


def reviewed_launches(view):
    from rules.arctic_sorties import guided_aircraft_used

    history = view.action_history
    return guided_aircraft_used(history["entries"][:history["cursor"]], view.movement_window())


def require_complete(view):
    state = orders(view)
    if state is not None and state.finished != set(SIDES):
        if state.phase == PURSUIT:
            raise ValueError("Finish both Pursuit naval segments before advancing to Air Return.")
        raise ValueError("Finish both sides in Movement Orders before advancing.")


def require_naval_side(view, side, *, cooperation=False, resolving_raid=False):
    state = orders(view)
    if state is None or not state.naval:
        return
    if state.pending_naval_raid() and not resolving_raid:
        raise ValueError("Resolve the declared air attack before resuming naval operations.")
    if cooperation:
        if state.can_cooperate(side):
            return
        if state.phase == PURSUIT:
            raise ValueError("Naval Cooperation is available during either Pursuit naval segment, before ground movement.")
        raise ValueError("Naval Cooperation belongs to the non-moving side.")
    if side != state.current:
        raise ValueError("Only the current side can move ships. Use Movement Orders to hand over.")


def pursuit_ground_issue(view):
    if view.movement_window()[2] != PURSUIT:
        return ""
    state = orders(view)
    if state is not None and state.current is not None:
        return "Complete both naval segments in Pursuit Orders before moving ground counters (R16a 9.B.4)."
    return ""


def sortie(view, side, kind, ids, target, *, check_bases=True):
    state = orders(view)
    if state is None or not state.air:
        return {}
    for row in state.pending(side):
        if row["kind"] == kind and row["target"] == list(target) and set(row["aircraft"]) == set(ids):
            state.require_resolution(row["mission"])
            for uid in ids:
                unit = view.units.get(uid)
                if check_bases and unit and restricted_base(state, tuple(unit["hex_key"] or ())):
                    raise ValueError("An airbase under a declared attack can only intercept a raid against itself.")
            return {"movement_mission": row["mission"]}
    raise ValueError("Declare this exact mission, target and aircraft in Movement Orders before resolving it.")


def restricted_base(state, origin):
    if state is None or state.phase != RAIDS or not origin:
        return False
    # During the standard sequence the other side's future attack list is not yet known.
    return any(tuple(row["target"]) == origin for row in state.pending()
               if state.random or row["side"] == state.current)


def stage_raid(strike, target, side, committed, ruling, *, night_region=None):
    from game.cas_defense import CASDefense
    from rules.foundations import to_fraction

    bases = {}
    for uid, value in committed.items():
        unit, allegiance, rating = strike.rating(uid, target)
        if allegiance != side or not 0 < to_fraction(value) <= to_fraction(rating["ceiling"]):
            raise ValueError("Commit operational factors within the aircraft's envelope.")
        bases.setdefault(unit["hex_key"], []).append(uid)
    for site, ids in bases.items():
        strike.check_launch_capacity(site, side, ids)
    if night_region is not None:
        formation = {"night": True, "night_region": night_region}
        CASDefense(strike, target, side, [strike.view.units[uid] for uid in committed], [],
                   {"formation": formation}, label="Airbase attack")
    return record_order(strike.view, "declare", side, kind="airbase_strike", aircraft=list(committed),
                        target=list(target), loads={uid: str(to_fraction(value)) for uid, value in committed.items()},
                        ruling=ruling, **({"night_region": night_region} if night_region is not None else {}))


def stage_defense(strike, row, plan, ruling):
    from game.cas_defense import CASDefense

    view = strike.view
    target = tuple(row["target"])
    if row.get("night_region") and not plan.get("formation"):
        plan = {**plan, "formation": {"night": True, "night_region": row["night_region"]}}
    CASDefense(strike, target, row["side"], [view.units[uid] for uid in row["aircraft"] if uid in view.units],
               [], plan, label="Airbase attack")
    return record_order(view, "defend", opposite(row["side"]), mission=row["mission"], defense=plan, ruling=ruling)


def raid_resolution(view, target, side, committed, defense):
    from rules.air_engagement import surviving_formation
    from rules.foundations import to_fraction
    from rules.movement_sequence import plan_interceptors

    match = sortie(view, side, "airbase_strike", committed, target, check_bases=False)
    if not match:
        return match, committed, defense
    state = orders(view)
    mid = match["movement_mission"]
    if {uid: str(to_fraction(value)) for uid, value in committed.items()} != state.missions[mid]["loads"]:
        raise ValueError("Resolve the committed factors from the sealed raid order.")
    plan = state.defenses[mid]
    if defense is not None and defense != plan:
        raise ValueError("Resolve the sealed interception and AA assignments.")
    grounded = grounded_aircraft(view, state, state.missions[mid])
    active = {uid: value for uid, value in committed.items() if uid not in grounded}
    if not active:
        raise ValueError("No raid aircraft can launch. Record the grounded sortie in Movement Orders.")
    lost_fighters = [uid for uid in plan_interceptors(plan) if uid not in view.units]
    plan = {**plan, "interceptions": {uid: fighter for uid, fighter in plan["interceptions"].items()
                                    if uid in active and fighter not in lost_fighters}}
    if plan.get("formation") is not None:
        plan["formation"] = surviving_formation(plan["formation"], set(grounded) | set(lost_fighters))
    if grounded:
        match["raid_grounded"] = grounded
    if lost_fighters:
        match["raid_interceptors_lost"] = lost_fighters
    return match, active, plan
