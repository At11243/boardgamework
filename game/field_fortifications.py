"""Campaign construction, maintenance, and fortification evidence."""

from collections import defaultdict
from copy import deepcopy
from fractions import Fraction

from counters.counter_faces import face_pixmap
from counters.counter_state import stack_ids
from game.action_history import append_event, field_fortifications
from maps.mapping_fields import terrain_component_verified
from rules.coastal_defence import coastal_fortification_level
from rules.engineering import ENGINEERING_EVENT, engineering_bai_cost
from rules.field_fortifications import FIELD_EVENT, FIELD_PHASE, construction_rate
from rules.foundations import to_fraction
from rules.movement import classify_ground_unit_movement
from rules.opening_setup import opening_movement_restriction
from rules.sides import nationality_key
from rules.supply import ground_supply_effects
from rules.soviet_rail import assigned_factory_engineers
from rules.turn_sequence import non_phasing_side, phasing_side, unit_stacking_points


class FieldWorks:
    def __init__(self, view):
        self.view = view
        history = view.action_history
        self.entries = history["entries"][:history["cursor"]]
        self.ledger = field_fortifications(self.entries)

    def level(self, key):
        work = self.ledger.works.get(key)
        if work and self.view.hexes.get(key, {}).get("owner_side") == work["side"]:
            return work["level"]
        return 0

    def deep_defences_for_movement(self, key, definitions):
        """Find the actual Level 4 works for C16 p8's +1 MP charge."""
        view = self.view
        level = self.level(key)
        if level == 4:
            return True
        port_works = view.map_definitions.get(key, {}).get("port_fortification") == "Present"
        for uid in stack_ids(view.units, key):
            unit = view.units[uid]
            definition = definitions.get(unit["type_id"], {})
            if definition.get("review_status") != "Verified":
                continue
            face = view.effective_unit_face(unit)
            ratings = definition.get("ground", {}).get(face, {})
            kind = ratings.get("unit_type_override") or definition.get("unit_type")
            coastal = ratings.get("format") == "Coastal defense"
            if not coastal and kind != "Fortified Region (UR)" and ratings.get("format") != "Fortification level":
                continue
            try:
                printed = to_fraction(ratings.get("cd_level" if coastal else "fortification_level"))
            except ValueError:
                continue
            if printed.denominator != 1 or printed < 1:
                continue
            if coastal and (not port_works or printed > 8):
                if coastal_fortification_level(printed) == 4:
                    return True
            elif not coastal and printed == 4:
                return True
        return False

    def needs_combination(self, key, edges, *, hexsides=None):
        """Check whether other printed/counter defenses could contribute to this attack."""
        view = self.view
        props = view.map_definitions.get(key, {})
        if props.get("port_fortification") == "Present" or props.get("fortification") not in (None, "", "None", "Absent"):
            return True
        definitions = view.load_unit_definitions_lookup()
        for uid in stack_ids(view.units, key):
            kind = definitions.get(view.units[uid]["type_id"], {}).get("unit_type") or ""
            if any(label in kind.casefold() for label in ("fort", "coastal defense", "coastal defence", "coast defense")):
                return True
        if edges is None:
            return True
        sides = props.get("hexsides", {}) if hexsides is None else hexsides
        return any(sides.get(str(side), {}).get("fortification") not in ("None", "Absent")
                   for side in edges.values())

    def contributions_this_phase(self):
        window = self.view.movement_window()
        totals = defaultdict(Fraction)
        for entry in self.entries:
            row = entry.get("payload", {})
            if not isinstance(row, dict) or row.get("window") != window:
                continue
            if entry["kind"] == FIELD_EVENT and row["operation"] == "build":
                for change in row["counter_changes"]:
                    totals[change["unit_id"]] += to_fraction(change["mp"])
            elif entry["kind"] == ENGINEERING_EVENT and row["operation"] != "demolish_bridge":
                for change in row["counter_changes"]:
                    totals[change["unit_id"]] += to_fraction(change["mp"])
            elif entry["kind"] == "rail_work" and row["operation"] in ("regauge", "repair") and row.get("counter_change"):
                totals[row["counter_change"]["unit_id"]] += to_fraction(row["mp"])
        return totals

    def builders(self, site, *, unresolved_supply=None):
        view = self.view
        side = phasing_side(view.turn_state)
        definitions = view.load_unit_definitions_lookup()
        spent_engineering = self.contributions_this_phase()
        reserved = assigned_factory_engineers(view.units)
        from game.engineer_support import live_engineer_support
        reserved.update(member["unit_id"] for row in live_engineer_support(view).values() for member in row["engineers"])
        candidates = {}
        for uid in stack_ids(view.units, site):
            unit = view.units[uid]
            definition = definitions.get(unit["type_id"], {})
            face = view.effective_unit_face(unit)
            active = definition.get("ground", {}).get(face, {})
            kind = active.get("unit_type_override") or definition.get("unit_type")
            if kind not in ("Combat Engineer", "Construction Engineer"):
                continue
            reason, available, mode = "", 0, "Tactical"
            supply = view.ground_supply_status(unit)
            if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit"
                    or view.campaign_unit_side(definition) != side):
                reason = "Verify the engineer's type and acting side."
            elif uid in reserved:
                reason = "This engineer is assigned to Soviet factory commissioning."
            elif reason := opening_movement_restriction(unit, view.turn_state):
                pass
            elif view.overrun_movement_ended(unit):
                reason = "This engineer's movement has ended after an overrun."
            elif (supply if supply is not None else unresolved_supply) not in ("General", "Offensive", "E1"):
                reason = ("Record or review this engineer's supply." if supply is None
                          else f"Supply {supply} cannot support new construction.")
            else:
                finding = classify_ground_unit_movement(definition, active_face=face)
                if finding["status"] != "allowed" or finding["value"].get("is_rail_only"):
                    reason = "Review the engineer's printed ground movement allowance."
                elif view.counter_movement_allowance(unit)[1] != "Tactical":
                    reason = "Construction MPs require Tactical Movement (R16a 7.D.2.b.iii, 7.D.2.c)."
                else:
                    info = finding["value"]
                    allowance = to_fraction(info["effective_base_ma"])
                    allowance *= ground_supply_effects(supply or unresolved_supply)[0]
                    available = max(0, min(to_fraction(info["printed_ma"]) - spent_engineering[uid],
                                           allowance - view.movement_points_spent(unit)))
                    if available < 1:
                        reason = "No qualifying construction MP remains this phase."
            nation = nationality_key(definition.get("nationality") or "")
            stacking = unit_stacking_points(definition, active_face=face)
            size = stacking.get("value")
            if isinstance(size, dict):
                size = size["sp"]
            size = to_fraction(size) if stacking["status"] == "allowed" else None
            base = (Fraction(4 if nation in ("germany", "german") else 5) / size
                    if size in (Fraction(1, 2), 1, 2) else None)
            candidates[uid] = (available, mode, base, reason)
        return candidates

    def rate(self, site, base, *, reviewed=None, optional_frozen=False, bai_level=0):
        from game.interdiction import local_level

        bai_level = local_level(self.view, site, bai_level)
        effect = self.view.evaluate_hex_weather(site).get("value") or {}
        weather, mud = effect.get("weather"), effect.get("mud")
        if reviewed is not None:
            value = to_fraction(reviewed)
            if value <= 0:
                raise ValueError("Enter a positive reviewed cost per level in MPs.")
            return value + engineering_bai_cost(bai_level)
        if base is None:
            raise ValueError("Record a cost ruling for the engineer size outside the chart's battalion, regiment and brigade rows.")
        if weather not in ("G", "P", "S") or type(mud) is not bool:
            raise ValueError("Verify site weather and mud or enter the reviewed cost per level.")
        if optional_frozen and (effect.get("temperature") != "F" or (effect.get("frozen_tier") or 0) < 1):
            raise ValueError("The optional freezing multiplier needs the second consecutive Freezing turn or later.")
        return construction_rate(base, severe=weather == "S", mud=mud, optional_frozen=optional_frozen) + engineering_bai_cost(bai_level)

    def funded_rate(self, site, uid, base, *, reviewed=None, optional_frozen=False, bai_level=0, labour=None):
        rate = self.rate(site, base, reviewed=reviewed, optional_frozen=optional_frozen)
        small_city = None
        size = None
        if labour:
            from game.engineering_work import EngineeringWork
            view = self.view
            unit = view.units[uid]
            definition = view.load_unit_definitions_lookup()[unit["type_id"]]
            face = view.effective_unit_face(unit)
            kind = definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type")
            stacking = unit_stacking_points(definition, active_face=face)
            if stacking["status"] != "allowed":
                raise ValueError("Review the engineer's stacking points before assigning labour.")
            points = stacking["value"]
            size = to_fraction(points["sp"] if isinstance(points, dict) else points)
            rate, small_city = EngineeringWork(view).labour_rate(unit, kind, size, rate, labour, True)
        return rate + engineering_bai_cost(bai_level), small_city, size

    def build(self, site, levels, contributions, *, reviewed_rate=None, optional_frozen=False,
              unresolved_supply=None, ruling, bai_level=0, labour=None):
        view = self.view
        self.require_site(site, "movement_ground_and_air")
        from game.interdiction import local_level

        bai_level = local_level(view, site, bai_level)
        if type(levels) is not int or not 1 <= levels <= 2:
            raise ValueError("Choose one or two complete levels.")
        start = self.ledger.level(site)
        used = self.ledger.built[(view.turn_state["game_turn"], site)]
        if start + levels > 4 or used + levels > 2:
            raise ValueError("Build in order to Level 4, at most two levels in this hex per Game Turn.")
        builders = self.builders(site, unresolved_supply=unresolved_supply)
        changes, progress = [], Fraction(0)
        labour_by_city = defaultdict(Fraction)
        for uid, value in contributions.items():
            amount = to_fraction(value)
            if not amount:
                continue
            available, mode, base, reason = builders.get(uid, (0, None, None, "Select a verified engineer in this hex."))
            if not 1 <= amount <= available:
                raise ValueError(reason or f"{view.units[uid]['name']} can contribute at most {available} MP, with a minimum of 1 MP.")
            before = deepcopy(view.units[uid])
            spent = view.movement_points_spent(before)
            rate, city, size = self.funded_rate(site, uid, base, reviewed=reviewed_rate, optional_frozen=optional_frozen,
                                                bai_level=bai_level, labour=labour)
            if city:
                labour_by_city[city] += size
                if labour_by_city[city] > 1:
                    raise ValueError("A small city can support at most 1 SP of construction engineers.")
            after = {**before, "ground_movement": {"window": view.movement_window(),
                                                   "mode": mode, "spent": str(spent + amount)}}
            changes.append({"unit_id": uid, "before": before, "after": after, "mp": str(amount), "rate": str(rate)})
            progress += amount / rate
        if not changes:
            raise ValueError("Enter at least one MP from a contributing engineer.")
        if progress != levels:
            raise ValueError(f"Contributions complete {progress} levels. Fund exactly {levels} complete levels.")
        self.record(site, "build", ruling, from_level=start, levels=levels, counter_changes=changes,
                    reviewed_rate=reviewed_rate is not None, optional_frozen=optional_frozen,
                    unresolved_supply=unresolved_supply, bai_level=bai_level, labour=labour)

    def require_site(self, site, phase):
        view = self.view
        if (not view.board_records or view.history_blocked() or view.movement_window()[2] != phase
                or view.hexes.get(site, {}).get("owner_side") != phasing_side(view.turn_state)):
            raise ValueError("Select a friendly-owned hex in the applicable owning phase.")
        props = view.map_definitions.get(site, {})
        if not terrain_component_verified(props) or props.get("surface") not in ("Land", "Mixed land/water"):
            raise ValueError("Field fortifications require reviewed land-bearing terrain.")

    def record_existing(self, site, level, ruling):
        self.require_site(site, FIELD_PHASE)
        self.record(site, "record", ruling, level=level)

    def initial_findings(self):
        view = self.view
        side, enemy = phasing_side(view.turn_state), non_phasing_side(view.turn_state)
        window = tuple(view.movement_window()[:2])
        candidates = {site: work for site, work in self.ledger.works.items()
                      if work["side"] == side and (window, site) not in self.ledger.reviews}
        if not candidates:
            return {}
        definitions = view.load_unit_definitions_lookup()
        friendly, uncertain_friendly, supplied, uncertain_enemy = defaultdict(Fraction), set(), set(), set()
        for unit in view.units.values():
            site = unit["hex_key"]
            if site is None:
                continue
            definition = definitions.get(unit["type_id"], {})
            category = definition.get("counter_category")
            if category not in (None, "", "Unknown", "Ground unit"):
                continue
            allegiance = view.campaign_unit_side(definition)
            if definition.get("review_status") != "Verified" or category != "Ground unit" or allegiance is None:
                if allegiance in (None, side):
                    uncertain_friendly.add(site)
                if allegiance in (None, enemy):
                    uncertain_enemy.add(site)
                continue
            if allegiance == side and site in candidates:
                face = view.effective_unit_face(unit)
                result = unit_stacking_points(definition, active_face=face)
                if result["status"] == "allowed":
                    value = result["value"]
                    friendly[site] += to_fraction(value["sp"] if isinstance(value, dict) else value)
                else:
                    uncertain_friendly.add(site)
            elif allegiance == enemy:
                status = view.ground_supply_status(unit)
                if status in ("General", "Offensive"):
                    supplied.add(site)
                elif status is None:
                    uncertain_enemy.add(site)
        need_distance = any(friendly[site] < 1 for site in candidates)
        near = view.hex_distances(supplied, 25) if need_distance and supplied else {}
        uncertain = view.hex_distances(uncertain_enemy, 25) if need_distance and uncertain_enemy else {}
        findings = {}
        for site, work in candidates.items():
            if view.hexes.get(site, {}).get("owner_side") != side:
                status, reason = "pending", "Confirm ownership of the field works."
            elif friendly[site] >= 1:
                status, reason = "retained", f"{friendly[site]} friendly SP maintain the works."
            elif site in near:
                status, reason = "retained", f"Enemy ground forces in General Supply are {near[site]} hexes away."
            elif site in uncertain_friendly or site in uncertain:
                status, reason = "pending", "Verify friendly SP or the identity and supply of possible enemy forces within 25 hexes."
            else:
                status, reason = "remove", "Below 1 friendly SP and more than 25 hexes from enemy forces in General Supply."
            findings[site] = {**work, "status": status, "reason": reason}
        return findings

    def review(self, site, retain, ruling):
        view = self.view
        if view.movement_window()[2] != FIELD_PHASE or view.history_blocked():
            raise ValueError("Resolve field maintenance during the owning Initial Phase administration.")
        finding = self.initial_findings().get(site)
        if not finding or finding["status"] != "pending":
            raise ValueError("Select a field fortification with a pending Initial Phase ruling.")
        self.record(site, "retain" if retain else "remove", ruling, level=finding["level"])

    def record(self, site, operation, ruling, **fields):
        view = self.view
        row = {"site": site, "operation": operation, "side": phasing_side(view.turn_state),
               "window": view.movement_window(), "ruling": ruling.strip(), **fields}
        title = {"build": "Built field fortifications", "record": "Recorded existing field works",
                 "retain": "Retained field works", "remove": "Removed field works"}[operation]
        changes = row.get("counter_changes", ())
        images = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir) for change in changes}
        append_event(view.action_history, FIELD_EVENT, row, f"{title} at {view.mapped_hex_reference(site)}")
        view.apply_combat_counter_snapshots(changes, "after", images)
        view.stack_changed.emit()
        view.history_changed.emit()
