"""Board, carry, and land ground counters on a River Flotilla or RSP."""

from uuid import uuid4

from counters.counter_faces import face_pixmap
from counters.counter_state import stack_ids
from game.action_history import append_event
from game.ground_special_effects import active_kind
from game.river_movement import RiverMovement, inland_river_waterway
from maps.mapping_fields import terrain_component_verified
from rules.airborne import occupied_airborne_site
from rules.foundations import to_fraction
from rules.movement import MOVEMENT_MODE_MULTIPLIERS, classify_campaign_movement
from rules.river_battle import flotilla_capacity
from rules.sides import nationality_key
from rules.river_cargo import (ASSAULT_HANDLING_MP, RIVER_ASSAULT_RESULT, RIVER_CARGO, cargo_manifest, cargo_weight,
                               occupied_river_assault, river_landing, shipment_id, tactical_landings)
from rules.artillery_effects import ARTILLERY_HQ_TYPES
from rules.turn_sequence import pending_ground_attacks, phasing_side, unit_stacking_points


CITY_TYPES = {"Small City", "Major City", "Great City"}


def occupied_assault_site(unit, window):
    return occupied_airborne_site(unit, window) or occupied_river_assault(unit, window)


def _entries(view):
    history = view.action_history
    return history["entries"][:history["cursor"]]


class RiverCargo:
    def __init__(self, view):
        self.view = view
        self.plan = RiverMovement(view, windows=("movement_ground_and_air", "combat_resolution"))
        self.carrier = self.plan.uid
        self.site = self.plan.origin
        self.shipment = shipment_id(self.carrier)
        self.window = self.plan.window
        self.side = self.plan.side
        self.definition = self.plan.definitions[self.plan.unit["type_id"]]
        self.flotilla = self.definition["unit_type"] == "River Flotilla"
        self.capacity = flotilla_capacity(self.plan.unit.get("naval_hits", 0)) if self.flotilla else self.plan.points
        self.manifest = cargo_manifest(_entries(view), self.carrier)

    def require_river_hq(self):
        from game.river_engineer_hq import river_hq_issue
        edge = self.plan.start_edge
        if edge and (issue := river_hq_issue(self.view, self.side, [edge])):
            raise ValueError(issue)

    def _ground(self, unit, *, allow_stopped=False):
        from game.resource_logistics import qm_freight_issue

        if reason := qm_freight_issue(self.view, unit, "River"):
            raise ValueError(reason)
        ground = {key: value for key, value in unit.items() if key != "naval_cargo"}
        if not self.plan._ferry_ground_counter(ground) or not allow_stopped and self.view.overrun_movement_ended(unit):
            raise ValueError("Choose an available friendly ground counter with a reviewed movement face.")
        definition = self.plan.definitions[unit["type_id"]]
        face = self.view.effective_unit_face(unit)
        stacking = unit_stacking_points(definition, active_face=face, for_transport=True, unit=unit)
        if stacking["status"] != "allowed":
            raise ValueError("Review the ground counter's stacking size.")
        value = stacking["value"]
        sp = to_fraction(value["sp"] if isinstance(value, dict) else value)
        descriptors = definition.get("faces", {}).get(face, {}).get("descriptors") or ()
        heavy = bool({"Heavy", "Heavy Equipment", "Motorized", "Semi-Motorized"} & set(descriptors))
        movement = classify_campaign_movement(definition, ground, active_face=face)["value"]
        heavy = heavy or movement.get("is_motorised", False) or movement.get("is_semi_motorised", False)
        kind = active_kind(definition, face) or ""
        heavy = heavy or kind in ARTILLERY_HQ_TYPES
        if movement.get("is_rail_only"):
            raise ValueError("Rail-only counters cannot board this transport.")
        trained = "Amphibious" in descriptors
        return {"sp": str(sp), "heavy": heavy, "trained": trained, "bonus": trained or kind == "Commando/Special Forces"}

    def candidates(self, operation):
        if operation == "withdraw":
            return {uid: unit for uid, unit in self.view.units.items()
                    if (landing := river_landing(unit, self.window)).get("carrier") == self.carrier
                    and landing.get("follow_through") and unit["hex_key"] == tuple(landing["target"])}
        return {uid: unit for uid, unit in self.view.units.items()
                if (unit.get("naval_cargo") == self.shipment if operation != "load"
                    else unit["hex_key"] == self.site and self.plan._ferry_ground_counter(unit))}

    def record_stock(self, operation, *, ruling, stock_id=None, nation="", lp_thirds=0, gsp="0", convert=False):
        from game.resource_logistics import port_delivery
        from game.supply_profiles import emplaced_terminal
        self.require_river_hq()

        if self.window[2] != "movement_ground_and_air" or self.flotilla or operation not in ("load", "unload") or not ruling.strip():
            raise ValueError("Select River Shipping Points and record the stockpile handling evidence.")
        if operation == "load":
            nation = nationality_key(nation)
            if not any(nationality_key(row["name"]) == nation
                       for row in self.view.campaign_identity().nations_on(self.side)):
                raise ValueError("Choose a friendly campaign nation for these supplies.")
            stock_id = uuid4().hex
            cargo = {"kind": "stock", "nation": nation, "lp_thirds": lp_thirds, "gsp": str(to_fraction(gsp))}
            if lp_thirds and emplaced_terminal(self.view, nation, self.site):
                cargo["from_terminal"] = True
        else:
            cargo = self.manifest.get(stock_id, {})
            if cargo.get("kind") != "stock":
                raise ValueError("Choose a supply consignment aboard these RSPs.")
        cargo_weight(cargo)
        self._site_ok(require_waterway=True)
        if (self.site in self.view.enemy_ground_hexes(self.side, self.plan.definitions)
                or cargo["lp_thirds"] and not self.plan.routes.port(self.site)):
            raise ValueError("Use an uncontested friendly river bank, with a verified port for LP handling.")
        row = {"window": self.window, "carrier": self.carrier, "side": self.side, "site": list(self.site),
               "station": list(self.site), "operation": operation, "cargo": cargo, "stock_id": stock_id,
               "capacity": self.capacity, "ruling": ruling.strip(), "counter_changes": [], "ownership_changes": []}
        if operation == "unload":
            row.update(port_delivery(self.view, cargo["nation"], self.site, cargo["lp_thirds"],
                                     from_terminal=cargo.get("from_terminal"), convert=convert))
        append_event(self.view.action_history, RIVER_CARGO, row, f"{operation.title()} LP/GSP · river transport")
        self.view.stack_changed.emit()
        self.view.history_changed.emit()
        return row

    def _site_ok(self, *, discharge=False, require_waterway=False):
        props = self.view.map_definitions.get(self.site, {})
        if (not terrain_component_verified(props) or props.get("surface") not in ("Land", "Mixed land/water")
                or self.view.hexes.get(self.site, {}).get("owner_side") != self.side):
            raise ValueError("Ordinary river cargo needs a verified friendly bank.")
        port = self.plan.routes.port(self.site)
        if discharge and (self.flotilla or not port):
            city = (props.get("settlement") or {}).get("type") in CITY_TYPES
            if not city and set(props.get("terrain") or ()) != {"Clear"}:
                raise ValueError("Unload at a river city or Clear terrain on the waterway.")
        if port and not require_waterway:
            return
        # The map combines lake and sea terrain. A completed, reviewed partial-lake leg is evidence of shore access.
        for edge in self.plan.routes.river_sides(self.site, True):
            try:
                inland_river_waterway(self.view, self.plan.routes, edge, True, shoreline=True)
            except ValueError:
                continue
            return
        latest = next((entry["payload"] for entry in reversed(_entries(self.view))
                       if entry["kind"] == "river_move" and entry["payload"]["unit_id"] == self.carrier), None)
        if (latest and (latest["window"] == self.window or require_waterway) and latest["steps"][-1]["waterway"] == "Partial Lake"
                and tuple(latest["steps"][-1]["bank"]) == self.site):
            return
        raise ValueError("Confirm an unfrozen river reach, a reviewed lake shore, or a river port at this bank.")

    def _assault_plan(self, ground, target, planned_turn, follow_through):
        if (not self.flotilla or not self.plan.routes.port(self.site) or not target
                or not terrain_component_verified(self.view.map_definitions.get(target, {}))
                or self.view.hexes.get(target, {}).get("owner_side") not in {"axis", "allied"} - {self.side}):
            raise ValueError("Combat-load a River Flotilla at a verified friendly port for a reviewed enemy target.")
        if self.view.ground_supply_status(ground) != "Offensive":
            raise ValueError("Amphibious assault cargo must embark in Offensive Supply.")
        cargo = self._ground(ground)
        if follow_through is not None:
            if (follow_through not in self.plan.routes.rail.neighbors(target)
                    or follow_through not in self.view.enemy_ground_hexes(self.side, self.plan.definitions)):
                raise ValueError("Choose an enemy-occupied ground attack hex adjacent to the tactical landing hex.")
            return {"target": list(target), "d_day": self.window[:2], "follow_through": list(follow_through)}
        if to_fraction(cargo["sp"]) < to_fraction("1/2"):
            raise ValueError("An amphibious assault needs at least half a stacking point.")
        if not cargo["trained"] and (type(planned_turn) is not int or not 1 <= planned_turn <= self.window[0] - 6):
            raise ValueError("Record an assault plan from at least six Game Turns before D-Day.")
        return {"target": list(target), "d_day": self.window[:2], "planned_turn": planned_turn}

    def _handling(self, unit, *, landing=False):
        allowance, mode = self.view.counter_movement_allowance(unit)
        charge = ASSAULT_HANDLING_MP * MOVEMENT_MODE_MULTIPLIERS[mode]
        prior = self.view.movement_points_spent(unit)
        spent = prior + charge
        short = spent > allowance
        if short and not landing:
            raise ValueError("Combat loading requires two tactical MPs remaining.")
        return {"window": self.window, "mode": mode, "spent": str(max(prior, min(spent, allowance)))}, short

    def record(self, operation, uid, *, ruling, target=None, planned_turn=None, follow_through=None):
        self.require_river_hq()
        phase = self.window[2]
        if (operation == "withdraw") != (phase == "combat_resolution"):
            raise ValueError("Use Ground Movement for cargo and landings, or Combat Resolution for tactical withdrawal.")
        if operation not in ("load", "unload", "land", "withdraw") or not ruling.strip() or uid not in self.candidates(operation):
            raise ValueError("Select an eligible cargo counter and record the river or landing evidence.")
        view = self.view
        unit = view.units[uid]
        cargo = self._ground(unit, allow_stopped=operation == "withdraw")
        owner_changes = []
        site = self.site
        after = dict(unit)
        committed = view.committed_movement(unit) or {}
        has_handling_charge = (operation == "load" and target is not None) or operation == "land"
        mode = view.counter_movement_allowance(unit)[1] if has_handling_charge else committed.get("mode")
        if operation != "withdraw" and mode == "Administrative":
            if issue := view.administrative_site_issue(site, self.side, {"definitions": self.plan.definitions}):
                raise ValueError(issue)
            if has_handling_charge:
                raise ValueError("An Administrative move cannot combat-load or land at an enemy shore (R16a 7.D.2.c.i).")
        if operation == "withdraw":
            landing = river_landing(unit, self.window)
            site = unit["hex_key"]
            if (not self.flotilla or self.site != tuple(landing["station"]) or landing.get("settled")
                    or site in view.enemy_ground_hexes(self.side, self.plan.definitions)
                    or any(tuple(attack["target_hex"]) in (site, tuple(landing["follow_through"]))
                           for attack in pending_ground_attacks(view.turn_state))
                    or sum(map(cargo_weight, self.manifest.values())) + cargo_weight(cargo) > self.capacity):
                raise ValueError("Withdraw after the associated combat, with room on the original flotilla at its landing station.")
            cargo["plan"] = None
            after.update(hex_key=None, naval_cargo=self.shipment,
                         river_landing={**landing, "settled": True})
        elif operation == "load":
            self._site_ok()
            if not self.flotilla and cargo["heavy"] and not self.plan.routes.port(site):
                raise ValueError("Heavy equipment on River Shipping Points must load at a verified port.")
            if uid in self.manifest or sum(map(cargo_weight, self.manifest.values())) + cargo_weight(cargo) > self.capacity:
                raise ValueError("This ground counter exceeds the carrier's remaining lift.")
            cargo["plan"] = self._assault_plan(unit, target, planned_turn, follow_through) if target else None
            if any(any((prior.get("plan") or {}).get(field) != (cargo["plan"] or {}).get(field)
                       for field in ("target", "d_day", "follow_through")) for prior in self.manifest.values()):
                raise ValueError("A combat-loaded carrier must serve a single assault target and D-Day.")
            if cargo["plan"]:
                after["ground_movement"], _ = self._handling(unit)
            after.update(hex_key=None, naval_cargo=self.shipment)
        else:
            if uid not in self.manifest:
                raise ValueError("This cargo has no matching boarding record.")
            cargo = self.manifest[uid]
            if operation == "unload":
                self._site_ok(discharge=True)
                if not self.flotilla and cargo["heavy"] and not self.plan.routes.port(site):
                    raise ValueError("Heavy equipment on River Shipping Points must unload at a verified port.")
            else:
                if sum(map(cargo_weight, self.manifest.values())) > self.capacity:
                    raise ValueError("The damaged flotilla lacks capacity for its current landing load.")
                site = self._landing_target(unit, cargo)
                for resident in stack_ids(view.units, site):
                    definition = self.plan.definitions.get(view.units[resident]["type_id"], {})
                    category = definition.get("counter_category")
                    if category in (None, "", "Unknown") or category == "Ground unit" and (
                        definition.get("review_status") != "Verified" or view.campaign_unit_side(definition) is None
                    ):
                        raise ValueError("Review every ground occupant of the landing hex before disembarking.")
                after["ground_movement"], short = self._handling(unit, landing=True)
                occupied = site in view.enemy_ground_hexes(self.side, self.plan.definitions)
                after["river_landing"] = {"target": list(site), "player_turn": self.window[:2],
                                          "occupied": occupied, "no_pursuit": short, "bonus": cargo["bonus"]}
                if follow := cargo["plan"].get("follow_through"):
                    after["river_landing"].update(follow_through=follow, carrier=self.carrier, station=list(self.site))
            if operation != "land" or not occupied:
                check = view.evaluate_stacking_at(site, [*stack_ids(view.units, site), uid], self.plan.definitions)
                if check["status"] != "allowed":
                    raise ValueError(check["explanation"])
            after.pop("naval_cargo")
            after.update(hex_key=site, stack_order=max((view.units[u]["stack_order"] for u in stack_ids(view.units, site)), default=-1)+1)
            if operation == "land" and not occupied:
                _, claimant = view.assess_hex_occupation(site, units_by_id={**view.units, uid: after})
                if claimant == self.side:
                    owner_changes = [{"key": list(site), "before": view.hexes[site].get("owner_side"), "after": self.side}]
        change = {"unit_id": uid, "before": unit, "after": after}
        pictures = {uid: face_pixmap(after, view.counter_project_dir)} if after["hex_key"] is not None else {}
        row = {"window": self.window, "carrier": self.carrier, "side": self.side, "site": list(site),
               "station": list(self.site), "operation": operation, "cargo": cargo, "capacity": self.capacity,
               "ruling": ruling.strip(), "counter_changes": [change], "ownership_changes": owner_changes}
        append_event(view.action_history, RIVER_CARGO, row, f"{operation.title()} {unit['name']} · river transport")
        view.apply_combat_counter_snapshots([change], "after", pictures)
        view.apply_hex_ownership(owner_changes, "after")
        view.stack_changed.emit()
        view.history_changed.emit()
        return row

    def _landing_target(self, unit, cargo):
        plan = cargo.get("plan")
        if (not self.flotilla or not plan or plan["d_day"] != self.window[:2]
                or self.view.ground_supply_status(unit) != "Offensive"):
            raise ValueError("Land combat-loaded flotilla cargo in Offensive Supply on its reviewed D-Day.")
        site = tuple(plan["target"])
        view = self.view
        if (site not in self.plan.routes.rail.neighbors(self.site)
                or view.hexes.get(site, {}).get("owner_side") not in {"axis", "allied"} - {self.side}):
            raise ValueError("The flotilla must be beside its planned enemy landing hex.")
        if (follow := plan.get("follow_through")) and tuple(follow) not in view.enemy_ground_hexes(self.side, self.plan.definitions):
            raise ValueError("The linked ground attack hex must still contain opposing ground forces before landing.")
        if self.plan.routes.river_edge(self.site, site)[0]:
            inland_river_waterway(view, self.plan.routes, (self.site, site), True, shoreline=True)
        else:
            props = view.map_definitions.get(site, {})
            self.plan._water_reach(self.site, "Partial Lake")
            if (not terrain_component_verified(props) or props.get("surface") not in ("Land", "Mixed land/water")
                    or (view.evaluate_hex_weather(site).get("value") or {}).get("frozen_tier") not in (0, 1)):
                raise ValueError("A lake landing needs a verified, unfrozen land-bearing target.")
        return site


def finish_river_assaults(view):
    """Settle this phase's surviving landing forces against exclusive control."""
    if pending_ground_attacks(view.turn_state):
        return
    window = view.movement_window()
    side = phasing_side(view.turn_state)
    enemies = view.enemy_ground_hexes(side, view.load_unit_definitions_lookup())
    for uid, unit in list(view.units.items()):
        landing = river_landing(unit, window)
        if not landing or landing.get("settled"):
            continue
        site = tuple(landing["target"])
        controlled = site not in enemies and (view.hexes[site].get("owner_side") == side
                      or view.assess_hex_occupation(site)[1] == side)
        after = {**unit, "river_landing": {**landing, "settled": True}} if controlled else None
        owners = []
        if controlled and view.hexes[site].get("owner_side") != side:
            owners.append({"key": list(site), "before": view.hexes[site].get("owner_side"), "after": side})
        change = {"unit_id": uid, "before": unit, "after": after}
        pictures = {uid: face_pixmap(after, view.counter_project_dir)} if after else {}
        row = {"window": window, "site": list(site), "side": side, "controlled": controlled,
               "counter_changes": [change], "ownership_changes": owners,
               "ruling": "R16a 9.K.4.f.i.4 requires exclusive control by the end of combat."}
        append_event(view.action_history, RIVER_ASSAULT_RESULT, row, f"{unit['name']} · river assault settlement")
        view.apply_combat_counter_snapshots([change], "after", pictures)
        view.apply_hex_ownership(owners, "after")
        view.stack_changed.emit()
        view.history_changed.emit()


def tactical_follow_through_missing(view, window):
    landings = list(tactical_landings(_entries(view), window))
    landing_force = {row["counter_changes"][0]["unit_id"] for row in landings}
    required = {tuple(row["cargo"]["plan"]["follow_through"]) for row in landings}
    declared = {tuple(attack["target_hex"]) for attack in view.turn_state["declared_attacks"]
                if set(attack["attacker_ids"]) - landing_force}
    return required - declared


def tactical_movement_blocked(view, unit, window, landing):
    if not landing.get("follow_through"):
        return False
    if window[2] != "pursuit_movement":
        return True
    if unit["hex_key"] != tuple(landing["target"]):
        return False
    side = phasing_side(view.turn_state)
    nearby = {key for key, _ in view.movement_neighbors(unit["hex_key"], {})} if unit["hex_key"] else set()
    definitions = view.load_unit_definitions_lookup()
    return not any(other["hex_key"] in nearby and (definition := definitions.get(other["type_id"], {}))
                   and definition.get("counter_category") == "Ground unit" and definition.get("review_status") == "Verified"
                   and view.campaign_unit_side(definition) == side and view.ground_supply_status(other) in ("General", "Offensive")
                   for other in view.units.values())
