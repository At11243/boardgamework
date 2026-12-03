"""Prepare fire support in the naval segment and apply it to the later ground battle."""
from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.naval_spotting import NavalSpotting
from game.naval_task_groups import NavalTaskGroups
from game.soviet_naval_maintenance import SovietNavalMaintenance
from maps.mapping_fields import terrain_component_verified
from rules.naval_gunfire import support_position, support_strength


def recorded_naval_support(view, site, side):
    history = view.action_history
    entries = history["entries"][:history["cursor"]]
    fired = {entry["payload"]["mission_id"] for entry in entries if entry["kind"] == "coastal_fire"}
    rows = []
    for entry in entries:
        row = entry.get("payload", {})
        if (entry["kind"] != "naval_gunfire" or row["side"] != side or tuple(row["site"]) != site
                or row["window"][:2] != view.movement_window()[:2]):
            continue
        if entry["action_id"] in fired or all(
            (unit := view.units.get(snapshot["unit_id"])) and unit.get("naval_ngs_spent")
            and unit["hex_key"] == tuple(row["before_group"]["site"]) for snapshot in row["counter_changes"]
        ):
            rows.append(row)
    return rows


class NavalGunfire:
    def __init__(self, view):
        self.view = view
        self.groups = NavalTaskGroups(view)

    def record(self, group, site, ship_ids, *, gunnery, spotted_gunnery=0, ruling):
        view, window = self.view, self.groups.require_window()
        before = self.groups.states().get(group)
        if (not before or group in self.groups.engagements() or not ruling.strip()
                or not ship_ids or len(ship_ids) != len(set(ship_ids)) or not set(ship_ids) <= set(before["members"])):
            raise ValueError("Choose available ships and a firing position, and review the adjacent sea zone and response to fire.")
        side = self.groups.group_side(group)
        self.groups.check_side_order(side, window)
        maintenance = SovietNavalMaintenance(view)
        maintenance.require_assigned(set(ship_ids))
        maintenance.ledger.activity(ship_ids, window[0], True)
        props = view.map_definitions.get(site, {})
        if not terrain_component_verified(props) or props.get("surface") not in ("Mixed land/water", "Land"):
            raise ValueError("Choose a verified coastal or first inland battle hex.")
        inland = props["surface"] == "Land"
        if inland and not any(
                terrain_component_verified(view.map_definitions.get(key, {}))
                and view.map_definitions[key].get("surface") == "Mixed land/water"
                for key, _ in view.movement_neighbors(site, {})):
            raise ValueError("An inland target must border a verified coastal hex. Count long-range guns only.")
        after = support_position(before, window)
        strength = support_strength(gunnery, spotted_gunnery)
        definitions = view.load_unit_definitions_lookup()
        changes = []
        for uid in ship_ids:
            unit = view.units.get(uid)
            if (not unit or unit.get("naval_task_group") != group or unit["hex_key"] != tuple(before["site"])
                    or unit.get("naval_ammo_spent") or unit.get("naval_ngs_spent") or unit.get("naval_port_work")):
                raise ValueError("Every selected ship must be available and fully munitioned.")
            definition = definitions.get(unit["type_id"], {})
            profile = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            if definition.get("review_status") != "Verified" or profile.get("gunnery") in (None, "", "N/A", "Unknown"):
                raise ValueError("Review the ship's printed gunnery before using it for support.")
            changes.append({"unit_id": uid, "before": unit, "after": {**unit, "naval_ammo_spent": 1, "naval_ngs_spent": True}})
        enemy = "allied" if side == "axis" else "axis"
        row = {"window": window, "side": side, "site": list(site), "group_id": group, "before_group": before,
               "pre_spotted": group in NavalSpotting(view).spotted_groups(enemy),
               "after_group": after, "gunnery": str(gunnery), "spotted_gunnery": str(spotted_gunnery),
               "strength": str(strength), "ruling": ruling.strip(), "counter_changes": changes}
        pixmaps = {item["unit_id"]: face_pixmap(item["after"], view.counter_project_dir) for item in changes}
        append_event(view.action_history, "naval_gunfire", row, f"{before['name']} · {strength} combat gunnery factors")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
