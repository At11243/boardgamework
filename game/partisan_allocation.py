"""Apply the two pending partisan raid losses using one replayable transaction."""

from fractions import Fraction
from random import Random

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.naval_cargo import NavalCargo, reduced_embarked_unit
from game.naval_task_groups import NavalTaskGroups
from game.soviet_special_operations import soviet_partisan
from rules.foundations import to_fraction
from rules.convoy_scatter import lose_lift_step
from rules.dice import DiceService
from rules.naval_cargo import embarked_points
from rules.partisans import PARTISAN_ACTION, PARTISAN_ALLOCATION, partisan_shipping_damage
from rules.turn_sequence import phasing_side


def pending_partisan_losses(view):
    history = view.action_history
    entries = history["entries"][:history["cursor"]]
    allocated = {entry["payload"]["source_id"] for entry in entries if entry["kind"] == PARTISAN_ALLOCATION}
    return {entry["action_id"]: entry["payload"] for entry in entries if entry["kind"] == PARTISAN_ACTION
            and entry["payload"].get("outcome") in ("shipping_hits", "defection") and entry["action_id"] not in allocated}


def active_bands(view):
    definitions = view.load_unit_definitions_lookup()
    return {uid: unit for uid, unit in view.units.items() if unit["hex_key"] is not None
            and not unit.get("naval_cargo") and soviet_partisan(view, unit, definitions.get(unit["type_id"], {}))}


def port_shipping(view, site, groups):
    definitions = view.load_unit_definitions_lookup()
    pool = {}
    for uid, unit in view.units.items():
        if unit["hex_key"] != site or unit.get("naval_cargo"):
            continue
        definition = definitions.get(unit["type_id"], {})
        if definition.get("review_status") != "Verified" or view.campaign_unit_side(definition) != "axis":
            continue
        group = groups.get(unit.get("naval_task_group"))
        if group and (not group.get("port") or tuple(group["site"]) != site or uid not in group["members"]):
            continue
        ratings = (definition.get("naval") or {}).get(view.effective_unit_face(unit), {})
        code = ratings.get("ship_type")
        if code not in ("NSP", "LC", "SL"):
            continue
        field = (ratings.get("capacity_code") or "").removesuffix("D") if code == "NSP" else ratings.get("protection")
        rating = to_fraction(field)
        if rating.denominator != 1 or rating <= 0:
            raise ValueError("Review the docked shipment or vessel rating before drawing losses.")
        pool[uid] = {"code": code, "rating": int(rating)}
    return pool


def allocate_partisan_losses(view, source_id, *, bands=(), confirmed, ruling, draw=None):
    if not view.board_records or view.history_blocked() or not confirmed or not ruling.strip():
        raise ValueError("Confirm the pending partisan loss allocation and its evidence.")
    raid = pending_partisan_losses(view).get(source_id)
    if raid is None:
        raise ValueError("Choose a pending port or HQ raid result.")
    window = view.movement_window()
    if view.turn_state["at_game_turn_start"] or phasing_side(view.turn_state) != "allied":
        raise ValueError("Allocate the Soviet raid result during the Soviet Player Turn.")
    site = tuple(raid["site"])
    row = {"window": window, "site": list(site), "source_id": source_id, "operation": raid["outcome"],
           "quantity": str(raid["quantity"]), "ruling": ruling.strip(), "before_groups": {}, "after_groups": {}}
    if raid["outcome"] == "defection":
        candidates = active_bands(view)
        quota = min(raid["quantity"], len(candidates))
        if len(bands) != quota or len(set(bands)) != quota or any(uid not in candidates for uid in bands):
            raise ValueError(f"Choose {quota} implicated Soviet bands to remove.")
        changes = [{"unit_id": uid, "before": candidates[uid], "after": None} for uid in bands]
        row.update(remaining=str(raid["quantity"] - quota), allocations=[])
    else:
        # Use the raid's random action ID so reviewing an unresolved cargo case
        # or reopening the pending allocation cannot reroll the same damage.
        rng = Random(source_id)
        changes, detail = allocate_shipping(view, site, to_fraction(raid["quantity"]), draw or rng.randrange, DiceService(rng))
        row.update(detail)
    row["counter_changes"] = changes
    pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
               for change in changes if change["after"] is not None and change["after"]["hex_key"] is not None}
    label = f"Partisan loss allocation · {len(changes)} affected counter(s)"
    append_event(view.action_history, PARTISAN_ALLOCATION, row, label)
    view.apply_combat_counter_snapshots(changes, "after", pixmaps)
    view.history_changed.emit()
    view.stack_changed.emit()
    return row


def allocate_shipping(view, site, remaining, draw, dice_service):
    groups = NavalTaskGroups(view).states()
    pool = port_shipping(view, site, groups)
    updated, recorded = {}, []
    while remaining > 0 and pool:
        uid = sorted(pool)[draw(len(pool))]
        hit = min(remaining, 1)
        profile = pool[uid]
        after = partisan_shipping_damage(updated.get(uid, view.units[uid]), profile, hit)
        if after is None:
            pool.pop(uid)
        updated[uid] = after
        recorded.append({"unit_id": uid, "hits": str(hit), **profile})
        remaining -= hit
    lost = {uid for uid, after in updated.items() if after is None}
    whole = {uid: (after or {}).get("nsp_losses", 0) - view.units[uid].get("nsp_losses", 0)
             for uid, after in updated.items() if after is not None}
    affected = {group: state for group, state in groups.items()
                if lost.intersection(state["members"]) or (state.get("cargo") and any(whole.get(uid, 0) for uid in state["members"]))}
    revised, cargo_results = {}, {}
    for key, state in affected.items():
        members = [uid for uid in state["members"] if uid not in lost]
        cargo = dict(state.get("cargo", {}))
        if cargo:
            lift = NavalCargo(view).shipping_lift(state)
            count = sum(points if uid in lost else whole.get(uid, 0) for uid, points in lift.items())
            if count:
                rolls, ground = [], []

                def digit():
                    roll = dice_service.roll("1D10", purpose="Partisan port raid cargo allocation")
                    rolls.append(roll)
                    return roll["faces"][0]

                def ground_loss(item):
                    uid = item["unit_id"]
                    unit = updated.get(uid, view.units.get(uid))
                    if not unit or unit.get("naval_cargo") != key:
                        raise ValueError("The embarked counter does not match the docked convoy manifest.")
                    total_loss = count == sum(lift.values())
                    after, result = (None, None) if total_loss else reduced_embarked_unit(view, unit, item)
                    updated[uid] = after
                    ground.append({"unit_id": uid, "cargo": result, "counter": after,
                                   "sp": str(to_fraction(item["sp"]) - embarked_points(result))})
                    return result

                for capacity in range(sum(lift.values()), sum(lift.values()) - count, -1):
                    lose_lift_step(cargo, capacity, digit, ground_loss)
                cargo_results[key] = {"lift": lift, "rolls": rolls, "ground": ground}
        if members:
            revised[key] = {**state, "members": members}
            if "cargo" in state:
                revised[key]["cargo"] = cargo
        elif cargo:
            raise ValueError("A convoy without ships cannot retain cargo.")
    changes = [{"unit_id": uid, "before": view.units[uid], "after": after} for uid, after in updated.items()]
    return changes, {"allocations": recorded, "remaining": str(remaining), "before_groups": affected, "after_groups": revised,
                     "cargo_results": cargo_results}
