"""Move ground counters and LP/GSP into and out of an NSP convoy's manifest."""
from copy import deepcopy
from uuid import uuid4
from counters.counter_faces import face_pixmap, flipped_instance
from game.action_history import append_event
from game.naval_task_groups import NavalTaskGroups
from rules.foundations import to_fraction
from rules.coastal_artillery import emplacement_movement_reason
from rules.movement import MOVEMENT_MODE_MULTIPLIERS, classify_ground_unit_movement, movement_allowance_for_mode
from rules.naval_cargo import convoy_booking, surviving_srp
from rules.replacements import BRANCHES, chart_cost
from rules.supply import ground_supply_effects
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side, unit_stacking_points


def reduced_embarked_unit(view, unit, item):
    definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
    face = view.effective_unit_face(unit)
    other = "back" if face == "front" else "front"
    faces = definition.get("faces", {})
    current_status = faces.get(face, {}).get("status")
    other_status = faces.get(other, {}).get("status")
    new_unit, reduced = None, None
    if (definition.get("back_appearance") == "Printed image" and current_status != "Reduced"
            and other_status in (None, "", "Unknown")):
        raise ValueError(f"Review the alternate face of {unit['name']} before allocating shipping losses.")
    if current_status == "Full strength" and other_status == "Reduced":
        points = view.combat_stacking_points(definition, other, unit["name"])
        if 0 < points < to_fraction(item["sp"]):
            new_unit, _ = flipped_instance(unit, view.counter_project_dir)
            reduced = {**item, "sp": str(points)}
    retained = to_fraction(reduced["sp"]) if reduced else 0
    if to_fraction(item["sp"]) - retained <= 1:
        return new_unit, reduced
    full = next((name for name, data in faces.items() if data.get("status") == "Full strength"), face)
    full_sp = view.combat_stacking_points(definition, full, unit["name"])
    cost = chart_cost(definition, full, full_sp)
    service = nationality_key(definition.get("service") or "")
    label = nationality_key(definition.get("nationality") or "")
    nation = next((nationality_key(row["name"]) for row in view.player_setup["nations"]
                   if any(nationality_key(name) == label for name in (row["name"], *row.get("aliases", ())))), "")
    if not cost or not service or not nation or not sum(cost.values()):
        raise ValueError(f"Review {unit['name']}'s national service and replacement chart classification before splitting it.")
    shares = {branch: str(cost[branch] / sum(cost.values())) for branch in BRANCHES}
    survivor = surviving_srp(item, nation, service, shares, retained)
    return (new_unit, {**reduced, "companion_srp": survivor}) if reduced else (None, survivor)


class NavalCargo:
    def __init__(self, view):
        self.view = view
        self.groups = NavalTaskGroups(view)

    def capacity(self, state):
        total = sum(self.shipping_lift(state).values())
        if total < 1:
            raise ValueError("Convoy cargo requires at least one reviewed NSP.")
        return total

    def shipping_lift(self, state):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        lift = {}
        for uid in state["members"]:
            unit = view.units.get(uid)
            if not unit or unit["hex_key"] != tuple(state["site"]):
                raise ValueError("The convoy's manifest has changed.")
            definition = definitions.get(unit["type_id"], {})
            ratings = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            if ratings.get("ship_type") != "NSP":
                continue
            capacity = to_fraction((ratings.get("capacity_code") or "").removesuffix("D"))
            if definition.get("review_status") != "Verified" or capacity.denominator != 1 or capacity <= 0:
                raise ValueError("Review the NSP's printed shipping capacity.")
            remaining = int(capacity) - unit.get("nsp_losses", 0)
            if remaining <= 0:
                raise ValueError("Remove exhausted NSP counters from the convoy manifest.")
            lift[uid] = remaining
        return lift

    def ground_cargo(self, uid, side):
        view = self.view
        unit = view.units.get(uid)
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {}) if unit else {}
        if (not unit or definition.get("counter_category") != "Ground unit" or definition.get("review_status") != "Verified"
                or view.campaign_unit_side(definition) != side or unit.get("entrained") or view.overrun_movement_ended(unit)):
            raise ValueError("Select an available reviewed friendly ground unit off the train.")
        if reason := emplacement_movement_reason(unit):
            raise ValueError(reason)
        face = view.effective_unit_face(unit)
        movement = classify_ground_unit_movement(definition, active_face=face)
        stacking = unit_stacking_points(definition, active_face=face)
        if movement["status"] != "allowed" or stacking["status"] != "allowed" or movement["value"].get("is_rail_only"):
            raise ValueError("Review the ground unit's movement and stacking strength.")
        info = movement["value"]
        sp = stacking["value"]
        raw_sp = to_fraction(sp["sp"] if isinstance(sp, dict) else sp)
        multiplier = 3 if info.get("is_motorised") else 2 if info.get("is_semi_motorised") or info.get("is_cavalry") else 1
        descriptors = definition.get("faces", {}).get(face, {}).get("descriptors", [])
        heavy = multiplier == 3 or bool(info.get("is_semi_motorised")) or any(tag in descriptors for tag in ("Heavy Equipment", "Heavy"))
        return unit, {"kind": "unit", "unit_id": uid, "sp": str(raw_sp), "multiplier": multiplier, "heavy": heavy}, info

    def record(self, group, *, operation, ruling, unit_id=None, cargo_id=None, nation="", lp_thirds=0, gsp="0", theatre=""):
        view, window = self.view, self.groups.require_window()
        key = view.selected_hex_key
        before = self.groups.states().get(group)
        side = self.groups.group_side(group)
        if (not before or not before["port"] or tuple(before["site"]) != key or side != phasing_side(view.turn_state)
                or not self.groups.verified_port(key, side) or not ruling.strip()):
            raise ValueError("Use a convoy in the phasing side's verified friendly port and record the handling evidence.")
        control, _ = view.assess_hex_occupation(key)
        if (control and control != side) or key in view.enemy_ground_hexes(side, view.load_unit_definitions_lookup()):
            raise ValueError("Use an uncontested friendly port for ordinary convoy cargo.")
        self.groups.check_side_order(side, window)
        if operation == "unload":
            cargo = before.get("cargo", {}).get(cargo_id)
            if cargo is None:
                raise ValueError("Choose a consignment aboard this convoy.")
            if cargo.get("evacuation"):
                raise ValueError("Discharge evacuation SRPs through Amphibious Evacuation during the second naval segment.")
            unit_id = cargo.get("unit_id")
        elif operation == "load":
            cargo_id = uuid4().hex
            if unit_id:
                _, cargo, _ = self.ground_cargo(unit_id, side)
            else:
                nation = nationality_key(nation)
                if not any(nation == nationality_key(item["name"]) and item["allegiance"] == side for item in view.player_setup["nations"]):
                    raise ValueError("Choose a campaign nation supplying these stockpiles.")
                cargo = {"kind": "stock", "nation": nation, "lp_thirds": lp_thirds, "gsp": str(to_fraction(gsp)),
                         "heavy": lp_thirds > 0}
        else:
            raise ValueError("Choose loading or unloading.")
        changes = []
        if unit_id:
            unit, _, info = self.ground_cargo(unit_id, side)
            if operation == "load" and unit["hex_key"] != key or operation == "unload" and unit.get("naval_cargo") != group:
                raise ValueError("The ground unit must be at the departure port or aboard this convoy.")
            ground_window = [*window[:2], "movement_ground_and_air" if window[2] == "movement_naval_segments" else "pursuit_movement"]
            prior = unit.get("ground_movement", {})
            mode = prior["mode"] if prior.get("window") == ground_window else "Tactical"
            spent = to_fraction(prior["spent"]) if prior.get("window") == ground_window else 0
            debit = MOVEMENT_MODE_MULTIPLIERS[mode]
            allowance = to_fraction(movement_allowance_for_mode(info["effective_base_ma"], mode)["value"])
            if window[2] == "pursuit_movement":
                allowance, mode = view.counter_movement_allowance(unit)
                allowance = to_fraction(allowance)
                debit = 1
            if spent + debit > allowance * (ground_supply_effects(view.ground_supply_status(unit))[0]
                                            if window[2] == "movement_naval_segments" else 1):
                raise ValueError("The ground counter needs one tactical movement point for handling at a port.")
            updated = {**unit, "ground_movement": {"window": ground_window, "mode": mode, "spent": str(spent + debit)}}
            if operation == "load":
                updated.update(hex_key=None, naval_cargo=group)
            else:
                updated.pop("naval_cargo")
                order = max((other["stack_order"] for other in view.units.values() if other["hex_key"] == key), default=-1) + 1
                updated.update(hex_key=key, stack_order=order)
            changes = [{"unit_id": unit_id, "before": unit, "after": updated}]
        port = view.map_definitions[key]["port"]["type"]
        capacity = self.capacity(before)
        after, port_load, smp = convoy_booking(before, window, port, operation, cargo_id, cargo, capacity)
        row = {"window": window, "side": side, "site": list(key), "group_id": group, "operation": operation,
               "cargo_id": cargo_id, "cargo": cargo, "port_type": port, "capacity": capacity, "smp": smp,
               "port_load": str(port_load), "before_group": before, "after_group": after,
               "counter_changes": deepcopy(changes), "ruling": ruling.strip()}
        if cargo["kind"] == "srp":
            if not any(nationality_key(item["name"]) == cargo["nation"] and item["allegiance"] == side
                       for item in view.player_setup["nations"]):
                raise ValueError("The receiving convoy must belong to the SRP shipment's side.")
            row["theatre"] = nationality_key(theatre)
        pictures = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                    for change in changes if change["after"]["hex_key"] is not None}
        append_event(view.action_history, "naval_cargo", row, f"{before['name']} · {operation} convoy cargo")
        view.apply_combat_counter_snapshots(changes, "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
