"""Record beach evacuations using the campaign's naval and replacement ledgers."""

from uuid import uuid4

from game.action_history import append_event
from game.ground_special_effects import active_kind
from game.naval_routes import naval_weather
from game.naval_task_groups import NavalTaskGroups
from maps.mapping_fields import terrain_component_verified
from rules.amphibious_evacuation import (EVACUATION, EVACUATION_INITIAL, abandoned_equipment, capture_equipment,
                                          evacuation_beach_key, evacuation_booking, evacuation_equipment, evacuation_freight,
                                          evacuation_lift_factor)
from rules.foundations import to_fraction
from rules.naval_task_groups import TASK_GROUP_WINDOWS, naval_segment
from rules.replacements import chart_cost
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side


class AmphibiousEvacuation:
    def __init__(self, view):
        self.view = view
        self.window = view.movement_window()
        self.side = phasing_side(view.turn_state)
        self.groups = NavalTaskGroups(view)
        history = view.action_history
        self.entries = history["entries"][:history["cursor"]]
        self.ops = [entry["payload"] for entry in self.entries if entry["kind"] == EVACUATION]
        if not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]:
            raise ValueError("Open a campaign and complete the current action before recording an evacuation.")

    def beach(self, site):
        props = self.view.map_definitions.get(site, {})
        return (terrain_component_verified(props) and props.get("surface") in ("Land", "Mixed land/water")
                and self.view.hexes.get(site, {}).get("owner_side") == self.side
                and any(self.view.map_definitions.get(key, {}).get("surface") == "Water"
                        for key, _ in self.view.movement_neighbors(site, {})))

    def declarations(self):
        return {tuple(row["site"]) for row in self.ops if row["operation"] == "declare"
                and row["side"] == self.side and row["window"][:2] == self.window[:2]}

    def ground_at(self, site):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        return {uid: unit for uid, unit in view.units.items() if unit["hex_key"] == site
                and not unit.get("entrained") and not unit.get("mission")
                and (definition := definitions.get(unit["type_id"], {})).get("counter_category") == "Ground unit"
                and definition.get("review_status") == "Verified" and view.campaign_unit_side(definition) == self.side}

    def eligible_captures(self):
        previous = {row["reference"] for row in self.ops if row["operation"] == "capture"}
        loads = {}
        for row in self.ops:
            if row["operation"] == "embark" and row["side"] != self.side:
                loads.setdefault(evacuation_beach_key(row), []).append(row)
        return {batch[0]["reference"]: {**batch[0], "left": abandoned_equipment(batch)}
                for (_, _, site), batch in loads.items()
                if self.view.hexes.get(site, {}).get("owner_side") == self.side
                and not previous.intersection(row["reference"] for row in batch)
                and any(to_fraction(value) for row in batch for value in row["left"].values())}

    def declare(self, site, ruling):
        if self.window[2] not in EVACUATION_INITIAL or not self.beach(site) or site in self.declarations():
            raise ValueError("Declare each reviewed friendly beach once during the owning Initial Phase.")
        return self.commit("declare", site, ruling)

    def ship_lift(self, group, state):
        definitions = self.view.load_unit_definitions_lookup()
        lift = {}
        for uid in state["members"]:
            unit = self.view.units.get(uid, {})
            if unit.get("hex_key") != tuple(state["site"]):
                raise ValueError("The convoy's counter manifest has changed.")
            definition = definitions.get(unit["type_id"], {})
            ratings = definition.get("naval", {}).get(self.view.effective_unit_face(unit), {})
            code = ratings.get("ship_type")
            if code in ("NSP", "LC"):
                points = to_fraction((ratings.get("capacity_code") or "").removesuffix("D"))
                if definition.get("review_status") != "Verified" or points <= 0 or points.denominator != 1:
                    raise ValueError("Review the NSP and LC lift ratings before evacuating.")
                lift[uid] = [code, int(points) - unit.get("nsp_losses", 0)]
        if group in self.groups.engagements() or not sum(points for _, points in lift.values()):
            raise ValueError("Select an available shipping group outside transit combat.")
        return lift

    def sea_condition(self, group):
        return naval_weather(self.view, tuple(group["site"]), zone=group["zone"]).get("sea_condition")

    def embark(self, group, site, uid, *, landing_craft, ruling, basis=None, storm_throughput=None):
        view = self.view
        if self.window[2] not in TASK_GROUP_WINDOWS or site not in self.declarations() or not self.beach(site):
            raise ValueError("Embark during your first or second naval segment from a declared friendly beach.")
        self.groups.check_side_order(self.side, self.window)
        if site in view.enemy_ground_hexes(self.side, view.load_unit_definitions_lookup()):
            raise ValueError("The declared beach is contested by opposing ground counters.")
        before = self.groups.states().get(group)
        unit = self.ground_at(site).get(uid)
        adjacent = {key for key, _ in view.movement_neighbors(site, {})}
        if not before or before["port"] or tuple(before["site"]) not in adjacent or self.groups.group_side(group) != self.side or not unit:
            raise ValueError("Choose a counter at the beach and your first-segment convoy at its adjacent sea anchor.")
        if unit.get("ground_movement", {}).get("window") == [*self.window[:2], "pursuit_movement"]:
            raise ValueError("Embark before the ground counter uses Pursuit Movement.")
        lift = self.ship_lift(group, before)
        definition = view.load_unit_definitions_lookup()[unit["type_id"]]
        face = view.effective_unit_face(unit)
        sp = view.combat_stacking_points(definition, face, unit["name"])
        if basis is None:
            basis = chart_cost(definition, face, sp)
            if basis and definition.get("faces", {}).get(face, {}).get("status") == "Reduced" and definition.get("unit_size") == "Division":
                basis = {branch: value / 2 for branch, value in basis.items()}
        if basis is None:
            raise ValueError(f"Enter the reviewed Infantry, Armour and Artillery SRPs for {active_kind(definition, face) or unit['name']}.")
        identity = view.campaign_identity()
        nation_id = identity.nation_id(definition.get("nationality"))
        nation = nationality_key(identity.nations[nation_id]["name"]) if identity.side(nation_id) == self.side else ""
        service = nationality_key(definition.get("service") or "")
        if not nation or not service:
            raise ValueError("Review the evacuated counter's national service.")
        saved, left = evacuation_equipment(basis, sp, landing_craft)
        condition = self.sea_condition(before)
        beach_lift = {"segment": naval_segment(self.window), "factor": str(evacuation_lift_factor(condition, storm_throughput))}
        reference = uuid4().hex
        freight = evacuation_freight(saved, nation, service, reference, beach_lift=beach_lift)
        capacity = sum(points for _, points in lift.values())
        after = evacuation_booking(before, self.window, "embark", reference, freight, capacity)
        return self.commit("embark", site, ruling, group_id=group, before_group=before, after_group=after,
                           sea_at_embarkation=condition, beach_lift=beach_lift, storm_throughput=storm_throughput,
                           lift=lift, reference=reference, cargo=freight, landing_craft=landing_craft,
                           nation=nation, service=service, ground_sp=str(sp), basis={k: str(v) for k, v in basis.items()},
                           left={k: str(v) for k, v in left.items()}, counter_changes=[{"unit_id": uid, "before": unit, "after": None}])

    def arrive(self, group, reference, theatre, ruling):
        state = self.groups.states().get(group)
        if not state or self.groups.group_side(group) != self.side or not self.groups.verified_port(tuple(state["site"]), self.side):
            raise ValueError("Sail the evacuation convoy to a verified friendly port first.")
        self.groups.check_side_order(self.side, self.window)
        site = tuple(state["site"])
        if site in self.view.enemy_ground_hexes(self.side, self.view.load_unit_definitions_lookup()):
            raise ValueError("The receiving port must be uncontested.")
        lift = self.ship_lift(group, state)
        cargo = state.get("cargo", {}).get(reference)
        if not cargo or cargo.get("evacuation") != reference:
            raise ValueError("Choose the evacuation cargo aboard this convoy.")
        after = evacuation_booking(state, self.window, "arrive", reference, cargo, sum(points for _, points in lift.values()))
        return self.commit("arrive", site, ruling, group_id=group, reference=reference, cargo=cargo, lift=lift,
                           before_group=state, after_group=after, theatre=nationality_key(theatre),
                           port_type=self.view.map_definitions[site]["port"]["type"])

    def capture(self, reference, *, nation, service, theatre, ruling, manual_faces=None):
        if self.window[2] not in EVACUATION_INITIAL or not ruling.strip() or reference not in self.eligible_captures():
            raise ValueError("Review a captured evacuation beach during your Initial Phase.")
        nation, service, theatre = map(nationality_key, (nation, service, theatre))
        if not service or not theatre or not any(nationality_key(row["name"]) == nation
                                                 for row in self.view.campaign_identity().nations_on(self.side)):
            raise ValueError("Choose the capturing side's national service and theatre pool.")
        source = self.eligible_captures()[reference]
        roll = self.view.dice_service.roll("1D10", purpose="Capture abandoned evacuation equipment", manual_faces=manual_faces)
        recovered = capture_equipment(source["left"], roll["value"])
        return self.commit("capture", tuple(source["site"]), ruling, reference=reference, nation=nation, service=service,
                           theatre=theatre, roll=roll, recovered=recovered, left=source["left"], available_turn=self.window[0] + 2)

    def commit(self, operation, site, ruling, **details):
        row = {"operation": operation, "site": list(site), "window": self.window, "side": self.side,
               "ruling": ruling.strip(), "counter_changes": [], **details}
        append_event(self.view.action_history, EVACUATION, row, f"Amphibious evacuation · {operation}")
        self.view.apply_combat_counter_snapshots(row["counter_changes"], "after", {})
        self.view.stack_changed.emit()
        self.view.history_changed.emit()
        return row
