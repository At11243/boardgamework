"""Recover a warship seized at an Axis-held port during national defection."""

from fractions import Fraction

from rules.foundations import to_fraction
from rules.national_defection import DEFECTION_NAMES
from rules.naval_combat import HIT_POINTS
from rules.resources import ownership_changes
from rules.turn_sequence import phasing_side


DEFECTION_PRIZE = "defection_warship_prize"


def pending_defection_prizes(entries):
    prizes = {}
    for entry in entries:
        row = entry.get("payload")
        if entry["kind"] in DEFECTION_NAMES and row.get("result") == "defected":
            for change in row["counter_changes"]:
                uid = change["unit_id"]
                result = row["dispositions"].get(uid, {})
                if (change["before"] and change["before"]["hex_key"] and change["after"] is None
                        and result.get("mode") == "port" and result.get("result") == "captured"):
                    prizes[uid] = entry, change["before"]
        elif entry["kind"] == DEFECTION_PRIZE:
            prizes.pop(row["unit_id"], None)
    return prizes


def stable_axis_prize_port(entries, decision, site):
    return all(not any(tuple(change["key"]) == site for change in ownership_changes(entry))
               for entry in entries[entries.index(decision):])


def prize_hull(before, protection, stack_order):
    if type(protection) is not int or not 1 <= protection <= len(HIT_POINTS):
        raise ValueError("Review the warship's printed hull protection.")
    hull = HIT_POINTS[protection - 1]
    damage = to_fraction(before.get("naval_hits", 0)) + Fraction(hull, 2)
    if damage >= hull:
        return None
    after = {**before, "naval_owner": "axis", "naval_hits": float(damage) if damage.denominator != 1 else int(damage),
             "stack_order": stack_order}
    for key in ("naval_task_group", "naval_readiness", "naval_port_work", "naval_start_location", "naval_seaworthy_hits"):
        after.pop(key, None)
    return after


def record_defection_prize(view, uid, *, ruling):
    from counters.counter_faces import face_pixmap
    from game.action_history import append_event
    from game.naval_task_groups import NavalTaskGroups
    from game.port_capture import port_entries
    from rules.infrastructure_strike import port_damage_history
    from rules.opening_setup import PORT_BASING_CAPACITY, opening_port_basing, port_basing_entry

    entries = port_entries(view)
    candidate = pending_defection_prizes(entries).get(uid)
    site = view.selected_hex_key
    if view.history_blocked() or not ruling.strip() or not candidate or uid in view.units:
        raise ValueError("Select an unresolved captured warship and record the port and prize evidence.")
    decision, before = candidate
    if (site != before["hex_key"] or phasing_side(view.turn_state) != "axis"
            or not NavalTaskGroups(view).verified_port(site, "axis") or not stable_axis_prize_port(entries, decision, site)):
        raise ValueError("Use the original reviewed port during an Axis Player Turn. The port must have stayed Axis-held since defection.")
    definitions = view.load_unit_definitions_lookup()
    definition = definitions.get(before["type_id"], {})
    ratings = definition.get("naval", {}).get(view.effective_unit_face(before), {})
    raw = str(ratings.get("protection") or "")
    if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Naval unit"
            or not raw.isdecimal() or not ratings.get("ship_type") or ratings["ship_type"] in ("NSP", "LC")):
        raise ValueError("Review the individual combatant and its printed hull protection.")
    if before.get("landing_barge_cargo") or before.get("naval_cargo"):
        raise ValueError("Resolve the ship's carried cargo before accepting the prize.")
    window = view.movement_window()
    residents = [unit for unit in view.units.values() if unit["hex_key"] == site]
    first = 1 + max((unit["stack_order"] for unit in residents), default=-1)
    after = prize_hull(before, int(raw), first)
    if after is not None:
        props = view.map_definitions[site]
        capacity = port_damage_history(entries).military_capacity(site, window[0], PORT_BASING_CAPACITY[props["port"]["type"]])
        counted = [port_basing_entry(definitions.get(unit["type_id"], {}), view.effective_unit_face(unit), unit)
                   for unit in [*residents, after]]
        status, reason = opening_port_basing(props, counted, capacity_override=capacity)
        if status != "Ready":
            raise ValueError(reason)
    changes = [{"unit_id": uid, "before": None, "after": after}] if after is not None else []
    row = {"window": window, "site": list(site), "side": "axis", "ruling": ruling.strip(), "unit_id": uid,
           "source_id": decision["action_id"], "protection": int(raw), "stack_order": first, "counter_changes": changes}
    label = "Recovered defection warship" if after else "Defection prize lost to capture damage"
    pictures = {uid: face_pixmap(after, view.counter_project_dir)} if after else {}
    append_event(view.action_history, DEFECTION_PRIZE, row, f"{label} · {before['name']}")
    view.apply_combat_counter_snapshots(changes, "after", pictures)
    view.stack_changed.emit()
    view.history_changed.emit()
    return row


def validate_prize_source(entries, row):
    uid = row["unit_id"]
    pending = pending_defection_prizes(entries).get(uid)
    site = tuple(row["site"])
    if (not pending or pending[0]["action_id"] != row["source_id"] or pending[1]["hex_key"] != site
            or tuple(pending[0]["payload"]["window"][:2]) > tuple(row["window"][:2])
            or not stable_axis_prize_port(entries, pending[0], site)):
        raise ValueError("A defection prize needs the unused capture roll and unchanged original port.")
    before = pending[1]
    if before.get("landing_barge_cargo") or before.get("naval_cargo"):
        raise ValueError("A defection prize cannot retain carried cargo.")
    after = prize_hull(before, row["protection"], row["stack_order"])
    changes = [{"unit_id": uid, "before": None, "after": after}] if after else []
    if changes != row["counter_changes"]:
        raise ValueError("Preserve the captured warship instance and apply the recorded hull damage.")


def validate_defection_prize(row, canonical_key=tuple, hexes=None):
    from game.action_history import field_site, validate_facility_review

    _, changes = validate_facility_review(row, canonical_key, hexes, allow_arrival=True)
    site = field_site(row.get("site"), canonical_key, hexes)
    if (row.get("side") != "axis" or any(not isinstance(row.get(key), str) or not row[key] for key in ("source_id", "unit_id"))
            or type(row.get("protection")) is not int or not 1 <= row["protection"] <= len(HIT_POINTS)
            or type(row.get("stack_order")) is not int or row["stack_order"] < 0):
        raise ValueError("Record the captured warship, Axis port and verified hull protection.")
    return {**row, "site": list(site), "counter_changes": changes}
