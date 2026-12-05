"""Place ships that passed the national defection port-escape roll at sea."""

from uuid import uuid4

from rules.foundations import to_fraction
from rules.national_defection import DEFECTION_ESCAPE, DEFECTION_NAMES
from rules.naval_task_groups import surface_group_type


def pending_defection_escapes(entries):
    from game.action_history import counter_changes

    pending = {}
    for entry in entries:
        row = entry.get("payload")
        changes = counter_changes(entry)
        if entry["kind"] in ("place", "move", "remove") and entry.get("unit_id"):
            changes = [{"unit_id": entry["unit_id"], "before": entry.get("before"), "after": entry.get("after")}]
        for change in changes:
            before, after = change.get("before"), change.get("after")
            if not before or not after or before.get("hex_key") != after.get("hex_key"):
                pending.pop(change["unit_id"], None)
        if entry["kind"] in DEFECTION_NAMES and row.get("result") == "defected":
            for uid, result in row["dispositions"].items():
                if result.get("result") == "escape":
                    pending[uid] = entry
    return pending


def escape_group(row, name, members):
    old = row["before_group"]
    if old is None:
        if row.get("ship_code") == "SSF":
            return None
        kind, allowance = surface_group_type([(row["ship_code"], to_fraction(row["speed"]))])
        old = {"name": name, "members": members, "kind": kind, "allowance": allowance, "fuel": row["escape_fuel"]}
    window = row["window"]
    segment = (window[0] - 1) * 4 + window[1] * 2 + int(window[2] == "pursuit_movement")
    return {**old, "site": row["anchor"], "zone": row["zone"], "port": False,
            "at_sea_since": segment, "segment": None, "spent": 0}


def escape_snapshots(row, ships):
    changes = []
    for index, before in enumerate(ships):
        after = {**before, "hex_key": tuple(row["anchor"]), "stack_order": row["stack_order"] + index,
                 "naval_owner": "allied"}
        if row["group_id"] is not None:
            after["naval_task_group"] = row["group_id"]
        for field in ("naval_start_location", "naval_port_work", "naval_readiness"):
            after.pop(field, None)
        changes.append({"unit_id": before["unit_id"], "before": before, "after": after})
    return changes


def record_defection_escape(view, uid, anchor, *, escape_fuel, ruling):
    from counters.counter_faces import face_pixmap
    from game.action_history import append_event
    from game.naval_routes import naval_route_state
    from game.naval_task_groups import NavalTaskGroups
    from game.port_capture import port_entries
    from maps.mapping_fields import terrain_component_verified
    from rules.opening_setup import PORT_BASING_CAPACITY

    entries = port_entries(view)
    pending = pending_defection_escapes(entries)
    decision, unit = pending.get(uid), view.units.get(uid)
    site = view.selected_hex_key
    if view.history_blocked() or not ruling.strip() or not decision or not unit or unit["hex_key"] != site:
        raise ValueError("Select a ship with an unresolved defection escape roll at its original port.")
    fields = view.map_definitions.get(site, {})
    water = view.map_definitions.get(anchor, {})
    anchors, _ = naval_route_state(view)
    zone = anchors.get(site)
    if ((fields.get("port") or {}).get("type") not in PORT_BASING_CAPACITY or not fields.get("port_component_verification_source")
            or not zone or anchors.get(anchor) != zone or anchor not in view.hexes
            or water.get("surface") != "Water" or not terrain_component_verified(water)):
        raise ValueError("Review the original port and a verified open-water anchor in the same printed sea zone.")

    definitions, groups = view.load_unit_definitions_lookup(), NavalTaskGroups(view)
    gid = unit.get("naval_task_group")
    previous = groups.states().get(gid) if gid else None
    if gid and (not previous or not previous.get("port") or tuple(previous["site"]) != site
                or previous.get("cargo") or previous.get("refueling") or gid in groups.engagements()
                or groups.group_side(gid) != "allied"):
        raise ValueError("Resolve cargo, refuelling and combat before escaping with the docked Allied group.")
    members = previous["members"] if previous else [uid]
    ships = [view.units.get(member) for member in members]
    if any(not ship or ship["hex_key"] != site or pending.get(member) != decision
           or ship.get("naval_cargo") or ship.get("landing_barge_cargo")
           or view.campaign_unit_side(definitions.get(ship["type_id"], {}), ship) != "allied"
           for member, ship in zip(members, ships)):
        raise ValueError("Every ship in the escaping group needs the same unresolved decision and reviewed port.")
    first = 1 + max((ship["stack_order"] for ship in view.units.values() if ship["hex_key"] == anchor), default=-1)
    row = {"window": view.movement_window(), "site": list(site), "anchor": list(anchor), "zone": zone,
           "source_id": decision["action_id"], "side": "allied", "ruling": ruling.strip(), "group_id": gid or uuid4().hex,
           "before_group": previous, "stack_order": first}
    if previous is None:
        definition = definitions.get(unit["type_id"], {})
        rating = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
        if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Naval unit"
                or type(escape_fuel) is not int or escape_fuel < 0):
            raise ValueError("Review the independent vessel and its available fuel.")
        row.update(ship_code=rating.get("ship_type"), speed=rating.get("tactical_speed"), escape_fuel=escape_fuel)
        if row["ship_code"] == "SSF":
            row["group_id"] = None
    row.update(after_group=escape_group(row, unit["name"], members), counter_changes=escape_snapshots(row, ships))
    pictures = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir) for change in row["counter_changes"]}
    group = row["after_group"]
    name = group["name"] if group else unit["name"]
    append_event(view.action_history, DEFECTION_ESCAPE, row, f"Defection port escape · {name}")
    view.apply_combat_counter_snapshots(row["counter_changes"], "after", pictures)
    view.stack_changed.emit()
    view.history_changed.emit()
    return row


def validate_defection_escape(row, canonical_key=tuple, hexes=None):
    from game.action_history import field_site, validate_facility_review

    _, changes = validate_facility_review(row, canonical_key, hexes)
    site, anchor = (field_site(row.get(key), canonical_key, hexes) for key in ("site", "anchor"))
    group = row.get("before_group")
    ids = [change["unit_id"] for change in changes]
    submarine = group is None and row.get("ship_code") == "SSF"
    group_id = row.get("group_id")
    group_valid = group_id is None if submarine else isinstance(group_id, str) and bool(group_id)
    if (not ids or anchor == site or row.get("side") != "allied"
            or any(not isinstance(row.get(key), str) or not row[key] for key in ("zone", "source_id")) or not group_valid
            or type(row.get("stack_order")) is not int or row["stack_order"] < 0
            or any(change["before"].get("hex_key") not in (site, list(site)) for change in changes)):
        raise ValueError("Record the escaping ships and the reviewed sea-zone anchor.")
    if group is None:
        if (len(ids) != 1 or changes[0]["before"].get("naval_task_group")
                or type(row.get("escape_fuel")) is not int or row["escape_fuel"] < 0):
            raise ValueError("Review the independent ship's available fuel.")
    elif (not isinstance(group, dict) or group.get("members") != ids or group.get("site") != list(site)
          or group.get("port") is not True or group.get("cargo") or group.get("refueling")
          or any(change["before"].get("naval_task_group") != row["group_id"] for change in changes)):
        raise ValueError("The escaping roster must match its docked task group.")
    normalized = {**row, "site": list(site), "anchor": list(anchor), "group_id": group_id, "counter_changes": changes}
    if (row.get("after_group") != escape_group(normalized, changes[0]["before"]["name"], ids)
            or changes != escape_snapshots(normalized, [change["before"] for change in changes])):
        raise ValueError("Escape must preserve each ship and its reviewed fuel balance.")
    return normalized
