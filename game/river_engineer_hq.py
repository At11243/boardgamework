"""River HQs apply to reaches explicitly identified by a scenario source."""
from counters.counter_faces import face_pixmap, flipped_instance, identified_face
from game.action_history import append_event, counter_changes, ownership_changes
from game.engineer_support import support_entries
from rules.engineer_support import river_hq_records
from rules.engineering import ENGINEERING_EVENT
from rules.turn_sequence import phasing_side


def river_hq_issue(view, side, edges):
    if side != "axis" or not edges:
        return ""
    edges = {frozenset(edge) for edge in edges}
    for authority, project in river_hq_records(support_entries(view)).values():
        reaches = {frozenset(tuple(key) for key in reach) for reach in authority["reaches"]}
        if not edges & reaches:
            continue
        port = tuple(authority["site"])
        unit = view.units.get(project["hq"], {}) if project else {}
        if (not project or project["operation"] != "complete_river_hq" or unit.get("hex_key") != port
                or unit.get("active_face") != "back" or view.hexes.get(port, {}).get("owner_side") != side):
            return f"The scenario requires an operational River Engineer HQ for {authority['river']}."
    return ""


def river_hq_assignment_issue(view, uid):
    for authority, project in river_hq_records(support_entries(view)).values():
        if (project and project["hq"] == uid and view.units.get(uid, {}).get("hex_key") == tuple(authority["site"])
                and view.hexes.get(tuple(authority["site"]), {}).get("owner_side") == authority["side"]):
            return "Pack the assigned River Engineer HQ before moving it."
    return ""


class RiverEngineerHQ:
    def __init__(self, view):
        self.view = view

    def review(self, site, end, river, *, ruling):
        from game.water_transport import WaterRoutes
        view = self.view
        self.require(site, ruling)
        if not river.strip():
            raise ValueError("Identify the named scenario river and its source.")
        reaches = WaterRoutes(view).route(site, end, "river_general")
        return self.record("review_river_hq", site, river.strip(), ruling, reaches=[
            [list(key) for key in edge] for edge in reaches])

    def deploy(self, operation, river, uid=None, *, ruling):
        view = self.view
        entries = support_entries(view)
        authority, prior = river_hq_records(entries).get(river.casefold(), ({}, None))
        if not authority:
            raise ValueError("Record a scenario source and navigable river before selecting an HQ.")
        site = tuple(authority["site"])
        self.require(site, ruling)
        uid = uid if operation == "start_river_hq" else (prior or {}).get("hq")
        unit = view.units.get(uid, {})
        definition = view.load_unit_definitions_lookup().get(unit.get("type_id"), {})
        kind = definition.get("unit_type") or ""
        if (unit.get("hex_key") != site or unit.get("entrained") or definition.get("review_status") != "Verified"
                or definition.get("counter_category") != "Ground unit" or view.campaign_unit_side(definition) != "axis"
                or not ("Engineer" in kind or "HQ" in kind) or definition.get("back_appearance") != "Printed image"):
            raise ValueError("Use the scenario's verified River Engineer HQ with its printed operational reverse at the port.")
        changes = []
        if operation == "complete_river_hq":
            if not prior or prior["operation"] != "start_river_hq" or view.movement_window()[0] <= prior["window"][0]:
                raise ValueError("A River Engineer HQ takes a full turn to emplace.")
            previous = next((i for i, e in reversed(list(enumerate(entries))) if e.get("payload") is prior), None)
            if previous is None or any(
                any(change["unit_id"] == uid and (not change["after"] or change["after"].get("hex_key") != site
                                                  or change["after"].get("entrained")) for change in counter_changes(entry))
                or any(tuple(change["key"]) == site and change["after"] != "axis" for change in ownership_changes(entry))
                for entry in entries[previous + 1:]
            ):
                raise ValueError("The HQ must remain in the friendly port for its full emplacement turn.")
        if operation in ("start_river_hq", "complete_river_hq") and identified_face(
                unit, unit.get("face_assignment") or definition, view.counter_project_dir) != "front":
            raise ValueError("Start emplacement with the HQ's reviewed setup face showing.")
        if operation == "complete_river_hq" or operation == "pack_river_hq" and unit.get("active_face") == "back":
            assignment = unit.get("face_assignment") or {field: definition.get(field) for field in (
                "front_image", "back_image", "back_appearance", "blank_back_color")}
            after, _ = flipped_instance({**unit, "face_assignment": assignment}, view.counter_project_dir)
            changes = [{"unit_id": uid, "before": unit, "after": after}]
        return self.record(operation, site, authority["river"], ruling, hq=uid, changes=changes)

    def require(self, site, ruling):
        view = self.view
        if (not ruling.strip() or view.history_blocked() or view.movement_window()[2] != "initial_administration"
                or phasing_side(view.turn_state) != "axis" or view.hexes.get(site, {}).get("owner_side") != "axis"):
            raise ValueError("Record the HQ operation in Axis Initial Administration at its friendly river port.")

    def record(self, operation, site, river, ruling, *, changes=(), **fields):
        view = self.view
        changes = list(changes)
        pixmaps = {row["unit_id"]: face_pixmap(row["after"], view.counter_project_dir) for row in changes}
        append_event(view.action_history, ENGINEERING_EVENT, {
            "operation": operation, "site": list(site), "river": river, "side": "axis", "window": view.movement_window(),
            "ruling": ruling.strip(), "counter_changes": changes, **fields,
        }, f"{operation.replace('_', ' ').capitalize()} · {river}")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.history_changed.emit()
        view.stack_changed.emit()
