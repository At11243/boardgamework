"""Campaign engineer commitments used by movement, supply and naval work."""
from fractions import Fraction

from game.action_history import append_event, counter_changes, ownership_changes
from maps.mapping_fields import terrain_component_verified
from rules.engineer_support import (CONSTRUCTION, MUD_AIRBASE_PHASES, MUD_AIRBASE_SUPPORT,
                                    active_engineer_support, support_points)
from rules.engineering import ENGINEERING_EVENT
from rules.foundations import to_fraction
from rules.rail import RailState
from rules.turn_sequence import phasing_side, unit_stacking_points


def support_entries(view):
    history = view.action_history
    return history["entries"][:history["cursor"]]


def live_engineer_support(view, *, entries=None, windows=None):
    entries = support_entries(view) if entries is None else entries
    if not any(entry["kind"] == ENGINEERING_EVENT and "engineers" in entry["payload"]
               and entry["payload"]["operation"].startswith(("support_", "base_")) for entry in entries):
        return {}
    windows = RailState(entries, view.turn_state).turn_starts if windows is None else windows
    result = {}
    commitments = active_engineer_support(entries, windows, game_turn=view.turn_state["game_turn"])
    for uid, (index, row) in commitments.items():
        sites = {item["unit_id"]: tuple(item["site"]) for item in row["engineers"]}
        working_hexes = set(sites.values()) | {tuple(row["site"])}
        if any(view.units.get(engineer, {}).get("hex_key") != site for engineer, site in sites.items()):
            continue
        if any(view.hexes.get(site, {}).get("owner_side") != row["side"] for site in working_hexes):
            continue
        if any(change["unit_id"] in sites and (not change["after"]
                   or change["after"].get("hex_key") != sites[change["unit_id"]] or change["after"].get("entrained"))
               for entry in entries[index + 1:] for change in counter_changes(entry)):
            continue
        if any(tuple(change["key"]) in working_hexes and change["after"] != row["side"]
               for entry in entries[index + 1:] for change in ownership_changes(entry)):
            continue
        result[uid] = row
    return result


def engineer_support_issue(view, uid):
    for row in live_engineer_support(view).values():
        if any(uid == member["unit_id"] for member in row["engineers"]):
            label = "keeping an airbase open in mud" if row["operation"] == MUD_AIRBASE_SUPPORT else "beach or bridge support"
            return f"This engineer is committed to {label}."
    return ""


def reviewed_beach(view, site, side):
    props = view.map_definitions.get(site, {})
    return (terrain_component_verified(props) and props.get("surface") in ("Land", "Mixed land/water")
            and view.hexes.get(site, {}).get("owner_side") == side and any(
                terrain_component_verified(view.map_definitions.get(end, {}))
                and view.map_definitions[end].get("surface") == "Water" for end, _ in view.movement_neighbors(site, {})))


class EngineerSupport:
    def __init__(self, view):
        self.view = view

    def engineers(self, sites):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        side = phasing_side(view.turn_state)
        for uid, unit in view.units.items():
            if unit["hex_key"] not in sites or unit.get("entrained") or view.counter_housed(unit):
                continue
            definition = definitions.get(unit["type_id"], {})
            face = view.effective_unit_face(unit)
            kind = definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type")
            if (kind not in (*CONSTRUCTION, "Port Engineer") or definition.get("review_status") != "Verified"
                    or definition.get("counter_category") != "Ground unit" or view.campaign_unit_side(definition) != side):
                continue
            rating = unit_stacking_points(definition, active_face=face)
            if rating["status"] != "allowed":
                continue
            value = rating["value"]
            sp = to_fraction(value["sp"] if isinstance(value, dict) else value)
            if sp > 0:
                yield uid, {"unit_id": uid, "site": list(unit["hex_key"]), "sp": str(sp), "kind": kind}

    def assign(self, operation, site, selected, *, end=None, ruling, routine_soviet_bridge=False):
        view = self.view
        side, window = self.require(site, ruling)
        if operation == "support_bridge_loc":
            from game.rail_work import RailNetwork
            network = RailNetwork(view)
            bridge = network.state.bridge_works.get(frozenset((site, end)))
            if (not routine_soviet_bridge or not bridge or network.state.bridge_condition(bridge) != "soviet_major"
                    or not bridge["rail_lines"] or not network.reviewed(site, end)
                    or view.hexes.get(end, {}).get("owner_side") != side
                    or bridge.get("duration") == 40):
                raise ValueError("Review the destroyed Soviet major rail bridge and confirm that the 40-turn exception does not apply.")
        elif operation == MUD_AIRBASE_SUPPORT:
            from game.airbases import AirbaseOperations, muddy_runway_closure

            state = AirbaseOperations(view, site).initial()
            closed, issue = muddy_runway_closure(view, site, state, staffed=False)
            if issue:
                raise ValueError(issue)
            if window[2] not in MUD_AIRBASE_PHASES or not state or state["side"] != side or not closed:
                raise ValueError("Assign an engineer at a friendly airbase affected by mud during its Initial Phase.")
            end = None
        else:
            if window[2] not in ("initial_supply_and_events", "initial_administration") or not reviewed_beach(view, site, side):
                raise ValueError("Assign engineers during the owning Initial Phase at a reviewed friendly beach.")
            end = None
        sites = {site, end} - {None}
        choices = dict(self.engineers(sites))
        if not selected or len(set(selected)) != len(selected) or not set(selected) <= choices.keys():
            raise ValueError("Select eligible friendly engineers in the working hexes.")
        members = [choices[uid] for uid in selected]
        if operation not in ("support_bridge_loc", MUD_AIRBASE_SUPPORT) and any(
            view.ground_supply_status(view.units[uid]) != "Offensive" for uid in selected
        ):
            raise ValueError("Beach engineers need Offensive Supply and must remain at the beach for the Player Turn.")
        from rules.soviet_rail import factory_engineer_assignment_issue
        for uid in selected:
            if issue := factory_engineer_assignment_issue(view, uid):
                raise ValueError(issue)
        capacity = support_points(operation, members)
        fields = {"engineers": members, "capacity": capacity}
        if end:
            fields["end"] = list(end)
        return self.record(operation, site, ruling, **fields)

    def release(self, key, *, ruling):
        view = self.view
        side = phasing_side(view.turn_state)
        entries = support_entries(view)
        windows = RailState(entries, view.turn_state).turn_starts
        _, row = active_engineer_support(entries, windows, game_turn=view.turn_state["game_turn"]).get(key, (None, {}))
        if not row or row["side"] != side:
            raise ValueError("Choose a recorded friendly assignment to release.")
        site = tuple(row["site"])
        self.require(site, ruling, releasing=True)
        if row["operation"] == "support_beach_supply" and live_engineer_support(view).get(key):
            raise ValueError("Beach supply engineers must stay committed through the whole Player Turn.")
        if row["operation"] == "base_beach_craft":
            from game.naval_task_groups import NavalTaskGroups
            latest = {}
            for entry in support_entries(view):
                if entry["kind"] != "naval_task_group":
                    continue
                state = entry["payload"]
                if not state.get("hold") or state.get("beach_base"):
                    latest[state["group_id"]] = state
            live = NavalTaskGroups(view).states()
            if any(state.get("beach_base") == key and live.get(group, {}).get("members") for group, state in latest.items()):
                raise ValueError("Move the supported craft away from the beach before releasing their engineers.")
        return self.record("release_engineer_support", site, ruling, support_id=key)

    def require(self, site, ruling, *, releasing=False):
        view = self.view
        side, window = phasing_side(view.turn_state), view.movement_window()
        if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"] or not ruling.strip()
                or site not in view.hexes or not releasing and view.hexes[site].get("owner_side") != side):
            raise ValueError("Select a friendly campaign site and record the assignment evidence.")
        return side, window

    def record(self, operation, site, ruling, **fields):
        side, window = phasing_side(self.view.turn_state), self.view.movement_window()
        row = {"operation": operation, "site": list(site), "side": side, "window": window, "ruling": ruling.strip(),
               "counter_changes": [], **fields}
        result = append_event(self.view.action_history, ENGINEERING_EVENT, row,
                             f"{operation.replace('_', ' ').capitalize()} · {self.view.mapped_hex_reference(site)}")
        self.view.history_changed.emit()
        self.view.stack_changed.emit()
        return result
