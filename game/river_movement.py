"""Plan and record one or more inland river hexsides in Ground Movement."""

from collections import defaultdict
from fractions import Fraction

from counters.counter_faces import face_pixmap
from counters.counter_state import stack_ids
from game.action_history import append_event
from game.sea_ice import sea_ice_conditions
from game.soviet_politics import stavka_constraint
from game.water_transport import WaterRoutes
from maps.mapping_fields import terrain_component_verified
from rules.combat_odds import printed_ground_strength
from rules.movement import classify_campaign_movement
from rules.opening_setup import RIVER_UNIT_TYPES, opening_movement_restriction
from rules.river_movement import (FERRY_COSTS, RIVER_ALLOWANCE, RIVER_FERRY, RIVER_MOVE, RIVER_MOVEMENT_PHASE, RIVER_SUPPORT, RIVER_SUPPORT_PHASE,
                                  RIVER_SUPPORT_FACTORS, WATER_REACHES, river_edge_cost, river_movement_history, river_support_history)
from rules.river_cargo import cargo_manifest
from rules.turn_sequence import pending_ground_attacks, phasing_side
from rules.water_transport import WATERWAYS


def river_stack_points(definition, face, unit=None):
    code = RIVER_UNIT_TYPES.get(definition.get("unit_type"))
    if definition.get("counter_category") != "Naval unit" or code is None:
        return 0
    ratings = definition.get("naval", {}).get(face, {})
    if definition.get("review_status") != "Verified" or ratings.get("ship_type") != code:
        return None
    if code == "RF":
        return 1
    capacity = ratings.get("capacity_code")
    return max(0, int(capacity) - (unit or {}).get("nsp_losses", 0)) if capacity in ("1", "2", "3", "4", "5") else None


def river_bank_blocked(view, bank, side, definitions, residents=None):
    for unit in view.units.values() if residents is None else residents:
        if unit["hex_key"] != bank or unit.get("mission") or unit.get("naval_cargo"):
            continue
        definition = definitions.get(unit["type_id"], {})
        if definition.get("counter_category") != "Ground unit":
            continue
        allegiance = view.campaign_unit_side(definition)
        if allegiance in (side, "neutral"):
            continue
        defence = printed_ground_strength(definition, view.effective_unit_face(unit), attacking=False, unit=unit)
        if allegiance is None or defence is None:
            raise ValueError("This bank has a ground counter whose side or defence needs review.")
        if defence > 0:
            return True
    return False


def river_counter_available(unit):
    return unit is not None and unit["hex_key"] is not None and not any(
        unit.get(field) for field in ("mission", "naval_task_group", "naval_cargo", "naval_readiness", "naval_port_work")
    )


def river_carrier_committed(view, uid):
    history = view.action_history
    cargo = cargo_manifest(history["entries"][:history["cursor"]], uid)
    return any(row.get("plan") for row in cargo.values())


def inland_river_waterway(view, routes, edge, navigation_review, *, shoreline=False):
    a, b = edge
    if b not in routes.rail.neighbors(a) or a not in routes.rail.neighbors(b):
        raise ValueError("The river edge must have reciprocal map geometry.")
    kind, navigation = routes.river_edge(*edge)
    if (kind not in WATERWAYS or navigation == "Not navigable"
            or navigation != "Navigable" and not navigation_review):
        raise ValueError("The selected river edge needs a navigable stretch or reviewed navigation evidence.")
    for site in edge:
        props = view.map_definitions.get(site, {})
        surfaces = ("Land", "Mixed land/water") if shoreline else ("Land",)
        if not terrain_component_verified(props) or props.get("surface") not in surfaces:
            raise ValueError("The river edge needs verified land-bearing banks.")
        weather = view.evaluate_hex_weather(site)
        if weather["status"] != "allowed":
            raise ValueError("Roll weather for both banks before using the river.")
        if weather["value"]["frozen_tier"] >= 2:
            raise ValueError("Frozen rivers and canals cannot be navigated.")
    return kind


class RiverMovement:
    def __init__(self, view, *, windows=(RIVER_MOVEMENT_PHASE,)):
        self.view = view
        self.window = view.movement_window()
        self.side = phasing_side(view.turn_state)
        self.unit = view.units.get(view.selected_unit_id)
        if (not view.board_records or view.history_blocked() or self.window[2] not in windows
                or not river_counter_available(self.unit)):
            raise ValueError("Select a deployed River Flotilla or RSP during its side's Ground Movement.")
        if reason := opening_movement_restriction(self.unit, view.turn_state):
            raise ValueError(reason)
        self.definitions = view.load_unit_definitions_lookup()
        definition = self.definitions.get(self.unit["type_id"], {})
        if issue := view.campaign_control_issue(definition):
            raise ValueError(issue)
        self.nation = view.campaign_identity().nation_id(definition.get("nationality"))
        self.points = river_stack_points(definition, view.effective_unit_face(self.unit), self.unit)
        if not self.points or view.campaign_unit_side(definition) != self.side:
            raise ValueError("Select a phasing-side River Flotilla or RSP with verified ratings.")
        self.uid = self.unit["unit_id"]
        from game.interdiction import zone_levels

        self.bai = zone_levels(view) if definition.get("unit_type") == "River Flotilla" else {}
        self.origin = self.unit["hex_key"]
        history = view.action_history
        ledger = river_movement_history(history["entries"][:history["cursor"]])
        self.spent, prior, bank = ledger.get((tuple(self.window), self.uid), (Fraction(), None, None))
        if bank is not None and self.origin != bank:
            raise ValueError("The selected counter is no longer on its recorded river bank.")
        self.start_edge = tuple(sorted(prior)) if prior is not None else None
        self.routes = WaterRoutes(view)
        self.residents = defaultdict(list)
        for unit in view.units.values():
            if unit["unit_id"] != self.uid and not unit.get("mission") and not unit.get("naval_cargo"):
                self.residents[unit["hex_key"]].append(unit)
        self.local_zoi = {}
        self.ice = sea_ice_conditions(view)

    def _zone(self, bank):
        if bank not in self.local_zoi:
            self.local_zoi[bank] = self.view.get_hex_ezoi_level(bank, self.side)
        return self.local_zoi[bank]

    def _legal_bank(self, bank):
        if bank != self.origin and self.view.territorial_access(self.nation, bank, "ground") == "blocked":
            raise ValueError("Neutral territory requires reviewed transit permission (R16a 2.F.3).")
        if river_bank_blocked(self.view, bank, self.side, self.definitions, self.residents[bank]):
            raise ValueError("An enemy ground counter with a defence factor blocks this bank.")

    def _legal_end(self, bank):
        total = self.points
        for unit in self.residents[bank]:
            definition = self.definitions.get(unit["type_id"], {})
            if definition.get("unit_type") not in RIVER_UNIT_TYPES:
                continue
            side = self.view.campaign_unit_side(definition)
            if side is None:
                raise ValueError("Review the side of the river counter at the destination before stacking.")
            if side != self.side:
                continue
            points = river_stack_points(definition, self.view.effective_unit_face(unit), unit)
            if points is None:
                raise ValueError("Review the River Flotilla or RSP ratings at the destination before stacking.")
            total += points
        if total > 5:
            raise ValueError("At most five River Flotillas and RSPs combined may end movement in a hex.")

    def _quote(self, edge, bank, origin, spent, navigation_review, *, water_kind=None, shoreline=False):
        kind = (self._water_reach(bank, water_kind) if water_kind
                else inland_river_waterway(self.view, self.routes, edge, navigation_review, shoreline=shoreline))
        if bank not in edge:
            raise ValueError("Choose a bank that touches the selected edge.")
        self._legal_bank(bank)
        levels = [self._zone(origin), self._zone(bank)]
        cost = river_edge_cost(origin, bank, levels, water=bool(water_kind))
        from rules.interdiction import BAI_MOVE_COST

        bai_level = self.bai.get(bank, 0) if bank != origin else 0
        cost += BAI_MOVE_COST[bai_level]
        if spent + cost > RIVER_ALLOWANCE:
            raise ValueError("This river movement would exceed the 120-point allowance.")
        return {"banks": [list(site) for site in edge], "bank": list(bank), "waterway": kind,
                "ezoi": levels, "cost": str(cost), **({"bai_level": bai_level} if bai_level else {})}

    def _water_reach(self, site, kind):
        props = self.view.map_definitions.get(site, {})
        expected = "Water" if kind == "Full Lake" else "Mixed land/water"
        if (kind not in WATER_REACHES or not terrain_component_verified(props) or props.get("surface") != expected
                or kind == "Full Lake" and not set(props.get("terrain") or ()) & {"Lake/Sea", "Lakes", "Salt Lake"}):
            raise ValueError("The reviewed water reach must match the hex's verified surface.")
        weather = self.view.evaluate_hex_weather(site).get("value") or {}
        if (weather.get("frozen_tier") is None or weather["frozen_tier"] >= 2
                or self.ice.get(site) in ("full", "edge", "coastal")):
            raise ValueError("A water reach needs rolled weather and open water.")
        if kind == "Partial Sea" and weather.get("sea_condition") != "Calm":
            raise ValueError("Coastal river transit requires Calm sea conditions.")
        return kind

    def _edges(self, previous, bank, navigation_review):
        candidates = (self.routes.linked_sides(previous, navigation_review) if previous
                      else self.routes.river_sides(bank, navigation_review))
        return sorted(set(candidates))

    def quote(self, itinerary, *, navigation_review=False):
        spent, previous, bank = self.spent, self.start_edge, self.origin
        steps = []
        coast_entry = None
        for edge, chosen, *mode in itinerary:
            water_kind = mode[0] if mode else None
            last_kind = steps[-1]["waterway"] if steps else None
            if water_kind:
                if (not navigation_review or bank == chosen or set(edge) != {bank, chosen}
                        or chosen not in self.routes.rail.neighbors(bank)
                        or bank not in self.routes.rail.neighbors(chosen)):
                    raise ValueError("Water transit requires a reviewed connection to an adjacent hex.")
                if not terrain_component_verified(self.view.map_definitions.get(bank, {})):
                    raise ValueError("Water transit must start at a terrain-verified hex.")
                if water_kind == "Partial Sea" and coast_entry is None:
                    if previous is None:
                        raise ValueError("Enter the coast from a navigable river edge in this route.")
                    approach = self.routes.rail.neighbors(bank)
                    other = next(site for site in previous if site != bank)
                    if (approach[chosen] - approach[other]) % 6 not in (0, 1, 5):
                        raise ValueError("The river mouth must touch the coastal crossing.")
                    coast_entry = previous
                elif coast_entry is not None and water_kind != "Partial Sea":
                    raise ValueError("A coastal reach must exit through a navigable river.")
            else:
                if edge not in self._edges(previous, bank, navigation_review):
                    raise ValueError("Each river hexside must share a corner with the preceding edge.")
                if coast_entry is not None:
                    if (edge == coast_entry or chosen == bank
                            or self.view.map_definitions.get(chosen, {}).get("surface") != "Land"):
                        raise ValueError("Exit the coastal reach onto the bank of a different navigable river.")
                    coast_entry = None
            shore_access = last_kind in WATER_REACHES or (last_kind is None and navigation_review
                           and self.view.map_definitions.get(bank, {}).get("surface") == "Mixed land/water")
            step = self._quote(edge, chosen, bank, spent, navigation_review, water_kind=water_kind,
                               shoreline=not water_kind and shore_access)
            spent += Fraction(step["cost"])
            steps.append(step)
            previous, bank = (None if water_kind else edge), chosen
        return steps, spent, previous, bank

    def choices(self, itinerary, *, navigation_review=False, water_kind=None):
        _, _, previous, bank = self.quote(itinerary, navigation_review=navigation_review)
        options = []
        if water_kind:
            for chosen in self.routes.rail.neighbors(bank):
                edge = tuple(sorted((bank, chosen)))
                try:
                    steps, _, _, _ = self.quote([*itinerary, (edge, chosen, water_kind)], navigation_review=navigation_review)
                except ValueError:
                    continue
                options.append((edge, chosen, steps[-1]))
            return options
        for edge in self._edges(previous, bank, navigation_review):
            for chosen in edge:
                try:
                    steps, _, _, _ = self.quote([*itinerary, (edge, chosen)], navigation_review=navigation_review)
                except ValueError:
                    continue
                options.append((edge, chosen, steps[-1]))
        return options

    def commit(self, itinerary, *, navigation_review=False, ruling=""):
        if not itinerary:
            raise ValueError("Choose at least one river hexside and bank.")
        if navigation_review and not ruling.strip():
            raise ValueError("Record navigation evidence for the reviewed stretch.")
        steps, spent, _, bank = self.quote(itinerary, navigation_review=navigation_review)
        from game.river_engineer_hq import river_hq_issue
        from rules.river_cargo import cargo_manifest
        history = self.view.action_history
        if cargo_manifest(history["entries"][:history["cursor"]], self.uid):
            if issue := river_hq_issue(self.view, self.side, [item[0] for item in itinerary]):
                raise ValueError(issue)
        if steps[-1]["waterway"] in ("Full Lake", "Partial Sea"):
            raise ValueError("A river counter cannot finish in a full lake or partial sea hex.")
        self._legal_end(bank)
        after = {**self.unit, "hex_key": bank}
        changes = [{"unit_id": self.uid, "before": self.unit, "after": after}]
        pixmaps = {self.uid: face_pixmap(after, self.view.counter_project_dir)}
        row = {"window": self.window, "unit_id": self.uid, "origin": list(self.origin),
               "start_edge": [list(site) for site in self.start_edge] if self.start_edge else None,
               "navigation_review": navigation_review, "ruling": ruling.strip() or "Reviewed map navigation and rolled weather.",
               "steps": steps, "spent_before": str(self.spent), "spent_after": str(spent), "counter_changes": changes}
        view = self.view
        banks = {tuple(site) for step in steps for site in step["banks"]}
        new_hexes = {site: view.movement_hex_record(site) for site in banks if site not in view.hexes}
        append_event(view.action_history, RIVER_MOVE, row,
                     f"{self.unit['name']} followed {len(steps)} river hexside(s) to {view.mapped_hex_reference(bank)}")
        view.hexes.update(new_hexes)
        view.selected_hex_key = bank
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
        view.viewport().update()
        return row

    def ferry_units(self):
        """Ground counters on the station or an adjacent bank can book a crossing."""
        shores = self.routes.rail.neighbors(self.origin).keys() | {self.origin}
        return {unit["unit_id"]: unit for unit in self.view.units.values() if unit["hex_key"] in shores
                and self._ferry_ground_counter(unit)}

    def _ferry_ground_counter(self, unit):
        from game.terminal_qm_transport import shared_terminal_movement_issue
        from rules.terminal_supply import quartermaster_movement_issue

        definition = self.definitions.get(unit["type_id"], {})
        face = self.view.effective_unit_face(unit)
        return (definition.get("counter_category") == "Ground unit" and definition.get("review_status") == "Verified"
                and self.view.campaign_unit_side(definition) == self.side and not unit.get("mission")
                and not unit.get("naval_cargo") and not opening_movement_restriction(unit, self.view.turn_state)
                and not shared_terminal_movement_issue(self.view, unit)
                and not quartermaster_movement_issue(unit, definition, face)
                and classify_campaign_movement(definition, unit, active_face=face)["status"] == "allowed")

    def ferry(self, uid, destination, kind, *, ruling):
        view = self.view
        if river_carrier_committed(view, self.uid):
            raise ValueError("The flotilla is reserved for its combat-loaded landing force.")
        unit = self.ferry_units().get(uid)
        if kind not in FERRY_COSTS or not ruling.strip() or unit is None:
            raise ValueError("Choose a friendly ground counter, a ferry crossing, and record the map evidence.")
        origin = unit["hex_key"]
        direction = self.routes.rail.neighbors(origin).get(destination)
        if (direction is None or origin not in self.routes.rail.neighbors(destination)
                or self.origin not in (origin, destination)):
            raise ValueError("The selected ferry must be stationed on the chosen crossing.")
        props = [view.map_definitions.get(site, {}) for site in (origin, destination)]
        if any(not terrain_component_verified(p) or p.get("surface") not in ("Land", "Mixed land/water")
               for p in props) or any(view.hexes.get(site, {}).get("owner_side") != self.side for site in (origin, destination)):
            raise ValueError("Both ferry banks need verified land and friendly ownership.")
        self._legal_bank(origin)
        self._legal_bank(destination)
        constraint = stavka_constraint(view, uid)
        if constraint and (reason := constraint((origin, destination))):
            raise ValueError(reason)
        if kind == "river":
            inland_river_waterway(view, self.routes, (origin, destination), True, shoreline=True)
            from game.river_engineer_hq import river_hq_issue
            if issue := river_hq_issue(view, self.side, [(origin, destination)]):
                raise ValueError(issue)
        else:
            if all(p["surface"] == "Land" for p in props):
                raise ValueError("A full lake hexside must touch a reviewed lake shore.")
            if self.routes.river_edge(origin, destination)[0] in WATERWAYS:
                raise ValueError("The map records a river on this edge. Review it before booking a lake ferry.")
            for site in (origin, destination):
                weather = view.evaluate_hex_weather(site).get("value") or {}
                if (weather.get("frozen_tier") is None or weather["frozen_tier"] >= 2
                        or self.ice.get(site) in ("full", "edge", "coastal")):
                    raise ValueError("A lake ferry needs rolled weather and open water.")
        if self.unit.get("naval_hits", 0) >= 3:
            raise ValueError("A flotilla with three hits cannot provide ferry service.")
        surcharge, ferry_spent = FERRY_COSTS[kind]
        if self.spent + ferry_spent > RIVER_ALLOWANCE:
            raise ValueError("The ferry lacks the 18 MPs needed for a lake crossing.")
        allowance, mode = view.counter_movement_allowance(unit)
        cost, _, reason = view.movement_edge_cost(unit, origin, destination, direction, {
            "definitions": self.definitions, "mode": mode, "unit_side": self.side, "ezoi": {},
            "river_ferry": kind,
        })
        if cost is None:
            raise ValueError(reason)
        ground_cost = cost + surcharge
        spent = view.movement_points_spent(unit) + ground_cost
        if spent > allowance:
            raise ValueError("The ground counter cannot afford the ferry crossing and entry costs.")
        stack = view.evaluate_stacking_at(destination, [*stack_ids(view.units, destination), uid], self.definitions)
        if stack["status"] != "allowed":
            raise ValueError(stack["explanation"])
        after = {**unit, "hex_key": destination, "ground_movement": {
            "window": self.window, "mode": mode, "spent": str(spent),
        }}
        changes = [{"unit_id": uid, "before": unit, "after": after}]
        pixmaps = {uid: face_pixmap(after, view.counter_project_dir)}
        row = {"window": self.window, "unit_id": self.uid, "station": list(self.origin), "origin": list(origin),
               "destination": list(destination), "kind": kind, "ground_cost": str(ground_cost),
               "base_cost": str(cost), "spent_before": str(self.spent), "spent_after": str(self.spent + ferry_spent),
               "ruling": ruling.strip(), "counter_changes": changes}
        append_event(view.action_history, RIVER_FERRY, row, f"{unit['name']} crossed by {kind} ferry")
        view.selected_hex_key = destination
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row


def _active_support(view):
    history = view.action_history
    return river_support_history(history["entries"][:history["cursor"]])


def river_support_attacks(view, uid):
    """Show declared attacks with a ground attacker stacked on the flotilla's bank."""
    window = view.movement_window()
    unit = view.units.get(uid)
    if (not view.board_records or window[2] != RIVER_SUPPORT_PHASE or view.history_blocked()
            or not river_counter_available(unit)
            or river_carrier_committed(view, uid)
            or (tuple(window[:2]), uid) in _active_support(view)):
        return {}
    definitions = view.load_unit_definitions_lookup()
    definition = definitions.get(unit["type_id"], {})
    side = phasing_side(view.turn_state)
    if (definition.get("unit_type") != "River Flotilla"
            or river_stack_points(definition, view.effective_unit_face(unit)) != 1
            or view.campaign_unit_side(definition) != side):
        return {}
    origin = unit["hex_key"]
    routes = WaterRoutes(view)
    compatible = {}
    for attack in pending_ground_attacks(view.turn_state):
        target = tuple(attack["target_hex"])
        if target not in routes.rail.neighbors(origin):
            continue
        support_ids = []
        for attacker in attack["attacker_ids"]:
            other = view.units.get(attacker)
            ground = definitions.get(other["type_id"], {}) if other else {}
            if (other and other["hex_key"] == origin and not other.get("naval_cargo")
                    and ground.get("counter_category") == "Ground unit" and ground.get("review_status") == "Verified"
                    and view.campaign_unit_side(ground) == side):
                support_ids.append(attacker)
        if support_ids:
            compatible[attack["attack_id"]] = (target, support_ids)
    return compatible


def record_river_support(view, uid, attack_id, *, navigation_review=False, ruling=""):
    choices = river_support_attacks(view, uid)
    if attack_id not in choices:
        raise ValueError("Select an available River Flotilla stacked with a ground attacker in Declare All Attacks.")
    if navigation_review and not ruling.strip():
        raise ValueError("Record navigation evidence for the reviewed stretch.")
    origin = view.units[uid]["hex_key"]
    target, support_ids = choices[attack_id]
    kind = inland_river_waterway(view, WaterRoutes(view), (origin, target), navigation_review)
    row = {"window": view.movement_window(), "unit_id": uid, "attack_id": attack_id, "origin": list(origin),
           "target": list(target), "support_ids": support_ids, "waterway": kind, "side": phasing_side(view.turn_state),
           "factors": RIVER_SUPPORT_FACTORS, "navigation_review": navigation_review,
           "ruling": ruling.strip() or "Reviewed map navigation and rolled weather.", "counter_changes": []}
    append_event(view.action_history, RIVER_SUPPORT, row,
                 f"{view.units[uid]['name']} supports the attack at {view.mapped_hex_reference(target)}")
    view.history_changed.emit()
    return row


def river_support_factors(view, attack):
    """Only surviving flotillas with a participating ground stack contribute."""
    turn = tuple(view.movement_window()[:2])
    attack_ids = set(attack["attacker_ids"])
    factors = 0
    for (player_turn, uid), row in _active_support(view).items():
        origin = tuple(row["origin"])
        if (player_turn == turn and row["attack_id"] == attack.get("attack_id")
                and row["target"] == list(attack["target_hex"])
                and river_counter_available(unit := view.units.get(uid)) and unit["hex_key"] == origin
                and any(view.units.get(aid, {}).get("hex_key") == origin
                        for aid in attack_ids.intersection(row["support_ids"]))):
            factors += row["factors"]
    return factors
