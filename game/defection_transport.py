"""Held transport prizes originating in a recorded national defection."""

from rules.defection_transport import transport_prize
from rules.national_defection import DEFECTION_NAMES
from rules.port_capture import released_shipping
from rules.turn_sequence import phasing_side


DEFECTION_TRANSPORT_RELEASE = "defection_transport_release"


def pending_defection_transports(entries):
    held = {}
    for entry in entries:
        row = entry.get("payload")
        if entry["kind"] in DEFECTION_NAMES and row.get("result") == "defected":
            snapshots = {change["unit_id"]: change["before"] for change in row["counter_changes"]}
            for port in row["port_rolls"]:
                if port.get("recipient") != "axis":
                    continue
                for uid, prize_id in port["prize_ids"].items():
                    order = row["dispositions"][uid]
                    held[prize_id] = (entry["action_id"], order["available_turn"], transport_prize(
                        snapshots[uid], port["code"], port["capacities"][uid], order["captured_points"], prize_id))
        elif entry["kind"] == DEFECTION_TRANSPORT_RELEASE:
            held.pop(row["prize_id"], None)
    return held


def release_defection_transport(view, prize_id, *, nearest, ruling):
    from counters.counter_faces import face_pixmap
    from game.action_history import append_event
    from game.naval_task_groups import NavalTaskGroups
    from game.port_capture import port_entries
    from rules.infrastructure_strike import port_damage_history
    from rules.opening_setup import PORT_BASING_CAPACITY, opening_port_basing, port_basing_entry

    entries = port_entries(view)
    candidate = pending_defection_transports(entries).get(prize_id)
    site, window = view.selected_hex_key, view.movement_window()
    if (view.history_blocked() or not ruling.strip() or not nearest or not candidate or prize_id in view.units
            or phasing_side(view.turn_state) != "axis" or window[2] != "initial_administration"
            or not NavalTaskGroups(view).verified_port(site, "axis")):
        raise ValueError("Select the nearest reviewed Axis port and an unused prize in Axis Initial Administration.")
    source_id, available, prize = candidate
    if window[0] < available:
        raise ValueError(f"This transport remains in the prize pool until Game Turn {available}.")
    residents = [unit for unit in view.units.values() if unit["hex_key"] == site]
    order = 1 + max((unit["stack_order"] for unit in residents), default=-1)
    after = released_shipping(prize, site, order)
    definitions = view.load_unit_definitions_lookup()
    props = view.map_definitions[site]
    capacity = port_damage_history(entries).military_capacity(site, window[0], PORT_BASING_CAPACITY[props["port"]["type"]])
    counted = []
    for unit in [*residents, after]:
        definition, face = definitions.get(unit["type_id"], {}), view.effective_unit_face(unit)
        if definition.get("naval", {}).get(face, {}).get("ship_type") != "NSP":
            counted.append(port_basing_entry(definition, face, unit))
    status, reason = opening_port_basing(props, counted, capacity_override=capacity)
    if status != "Ready":
        raise ValueError(reason)
    row = {"window": window, "destination": list(site), "side": "axis", "ruling": ruling.strip(), "nearest": True,
           "source_id": source_id, "prize_id": prize_id, "counter_changes": [{"unit_id": prize_id, "before": None, "after": after}]}
    append_event(view.action_history, DEFECTION_TRANSPORT_RELEASE, row, f"Released defection transport · {after['name']}")
    view.apply_combat_counter_snapshots(row["counter_changes"], "after", {prize_id: face_pixmap(after, view.counter_project_dir)})
    view.stack_changed.emit()
    view.history_changed.emit()
    return row


def validate_defection_transport_release(row, canonical_key=tuple, hexes=None):
    from game.action_history import field_site, validate_facility_review

    window, changes = validate_facility_review(row, canonical_key, hexes, allow_arrival=True)
    site = field_site(row.get("destination"), canonical_key, hexes)
    if (row.get("side") != "axis" or window[2] != "initial_administration" or row.get("nearest") is not True
            or not isinstance(row.get("source_id"), str) or not row["source_id"] or len(changes) != 1
            or changes[0]["unit_id"] != row.get("prize_id") or changes[0]["before"] is not None
            or changes[0]["after"].get("hex_key") not in (site, list(site))):
        raise ValueError("Release an unused transport prize at its reviewed nearest friendly port.")
    return {**row, "destination": list(site), "counter_changes": changes}


def validate_defection_transport_source(entries, row):
    candidate = pending_defection_transports(entries).get(row["prize_id"])
    if (not candidate or candidate[0] != row["source_id"] or row["window"][0] < candidate[1]
            or (arrival := row["counter_changes"][0]["after"]) != released_shipping(
                candidate[2], tuple(row["destination"]), arrival["stack_order"])):
        raise ValueError("Release the original captured transport points once, at least six Game Turns after defection.")
