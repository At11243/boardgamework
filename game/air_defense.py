"""Review the defense of an air mission target before assigning or resolving combat."""
from game.action_history import append_event
from game.air_readiness import AirReadiness
from game.air_transfer import AirMission
from game.airbases import airbase_access_issue
from game.soviet_opening_air import SovietOpeningAir
from game.soviet_recovery import soviet_food_effects
from rules.air_operations import aircraft_wing_size
from rules.air_defense import air_to_air_result, antiaircraft_result, day_interception_range
from rules.foundations import floor_whole, to_fraction


AIR_DEFENSE_WINDOWS = (
    "movement_pre_airbase_attacks", "movement_pre_naval_spotting", "movement_naval_segments", "movement_ground_and_air",
    "combat_cas_and_carpet_bombing", "pursuit_movement", "air_return",
)


class AirDefense:
    def __init__(self, view, target):
        self.view = view
        self.target = target

    def interceptors(self, side, *, include_ids=False, require_target_control=True):
        view = self.view
        owner = view.hexes.get(self.target, {}).get("owner_side")
        control, claimant = view.assess_hex_occupation(self.target)
        if require_target_control and side not in (owner, control, claimant):
            return []
        definitions = view.load_unit_definitions_lookup()
        today = view.movement_window()[:2]
        mission = AirMission(view)
        opening = SovietOpeningAir(view)
        ready_by_base, fighters = {}, {}
        for unit in view.units.values():
            base = unit.get("air_base") or {}
            origin = unit["hex_key"]
            if (origin is None or base.get("kind") != "airbase" or tuple(base.get("hex_key") or ()) != origin
                    or unit.get("mission") or (unit.get("last_air_mission") or {}).get("player_turn") == today):
                continue
            definition = definitions.get(unit["type_id"], {})
            if view.campaign_unit_side(definition) != side:
                continue
            face = view.effective_unit_face(unit)
            limit = day_interception_range(definition, face)
            if limit is not None:
                limit = opening.intercept_limit(unit, definition, limit)
            if limit is None or airbase_access_issue(view, origin, side):
                continue
            if origin not in ready_by_base:
                saved = AirReadiness(view, origin).saved(side) if mission.friendly_owned(origin, side) else None
                ready_by_base[origin] = {row["unit_id"]: to_fraction(row["wings"]) for row in (saved or {}).get("aircraft", ())}
            if ready_by_base[origin].get(unit["unit_id"]) == aircraft_wing_size(definition, face):
                try:
                    mission.check_launch_capacity(origin, side, [unit["unit_id"]])
                except ValueError:
                    continue
                fighters.setdefault(origin, []).append((unit["unit_id"], unit["name"], limit))
        found = []
        for origin, group in fighters.items():
            distance = (0 if origin == self.target else
                        mission.distances(origin, [self.target], max(limit for _, _, limit in group)).get(self.target))
            if distance is not None:
                found.extend((uid, name, origin, distance, limit) if include_ids else (name, origin, distance, limit)
                             for uid, name, limit in group if distance <= limit)
        return sorted(found)

    def reviewed_light_aa(self, side):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        total = 0
        for unit in view.units.values():
            if unit["hex_key"] != self.target:
                continue
            definition = definitions.get(unit["type_id"], {})
            face = view.effective_unit_face(unit)
            if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit"
                    or view.campaign_unit_side(definition) != side):
                continue
            data = definition.get("ground", {}).get(face, {})
            kind = data.get("unit_type_override") or definition.get("unit_type", "")
            if "Heavy" in kind or "Positional" in kind or "Static" in kind:
                continue
            try:
                rating = to_fraction(data.get("antiaircraft"))
            except ValueError:
                continue
            total += max(0, rating)
        return floor_whole(total)

    def roll(self, side, strength, modifier, ruling, *, manual_faces=None, air_to_air=False, soviet_role=None, printed_acev=None):
        view = self.view
        if view.history_blocked() or self.target not in view.hexes or view.movement_window()[2] not in AIR_DEFENSE_WINDOWS:
            raise ValueError("Select a target in an air mission window and finish any active map action before rolling.")
        if side not in ("axis", "allied") or not ruling.strip():
            raise ValueError("Record the firing side, reviewed strength and final modifier.")
        evaluator = air_to_air_result if air_to_air else antiaircraft_result
        strength_key, kind, name = (("differential", "air_atac_review", "Air-to-air combat") if air_to_air else
                                    ("aa", "air_aa_review", "Antiaircraft combat"))
        review = {}
        if soviet_role is not None:
            food = soviet_food_effects(view)
            if (not air_to_air or not food.famine or type(printed_acev) is not int
                    or (side, soviet_role) not in (("allied", "firing"), ("axis", "opposing"))):
                raise ValueError("Identify the Soviet aircraft and its printed ACEV for this famine adjustment.")
            effective = food.acev(printed_acev)
            review["soviet_acev"] = {"role": soviet_role, "printed": printed_acev, "effective": effective,
                                    "original_modifier": modifier, "relief": food.relief}
            modifier += (effective - printed_acev) * (1 if soviet_role == "firing" else -1)
        evaluator(strength, 1, modifier)
        roll = view.dice_service.roll("1D10", manual_faces=manual_faces, purpose=name)
        result = evaluator(strength, roll["value"], modifier)
        append_event(view.action_history, kind, {
            "site": list(self.target), "side": side, "player_turn": view.movement_window()[:2],
            strength_key: strength, "modifier": modifier, "roll": roll, "ruling": ruling.strip(), **result, **review,
        }, f"{name} at {view.mapped_hex_reference(self.target)} · {result['result']}")
        view.history_changed.emit()
        return result
