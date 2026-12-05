"""Review the defense of an air mission target before assigning or resolving combat."""
from game.action_history import append_event
from game.air_readiness import AirReadiness
from game.air_transfer import AirMission, winter_air_issue
from game.airbases import airbase_access_issue, floatplane_base
from game.movement_sequence import orders, restricted_base, reviewed_launches
from game.initial_phase import naval_air_assignments, naval_air_role
from game.soviet_opening_air import SovietOpeningAir
from game.soviet_recovery import soviet_food_effects
from rules.air_operations import air_supply_allows_mission, aircraft_wing_size, u3_atac_modifier
from rules.air_defense import air_to_air_result, antiaircraft_result, day_interception_range
from rules.arctic_sorties import summer_interceptions
from rules.foundations import floor_whole, to_fraction
from rules.supply import supplied_ground_aa


AIR_DEFENSE_WINDOWS = (
    "movement_pre_airbase_attacks", "movement_pre_naval_spotting", "movement_naval_segments", "movement_ground_and_air",
    "combat_cas_and_carpet_bombing", "pursuit_movement", "air_return",
)


class AirDefense:
    def __init__(self, view, target):
        self.view = view
        self.target = target

    def interceptors(self, side, *, include_ids=False, require_target_control=True, airbase_attack=False, night=False):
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
        timing = orders(view)
        spent = reviewed_launches(view)
        reserved = {uid for row in timing.pending(side) for uid in row["aircraft"]} if timing and timing.air else set()
        assignments = naval_air_assignments(view)
        for unit in view.units.values():
            base = unit.get("air_base") or {}
            origin = unit["hex_key"]
            if (origin is None or base.get("kind") != "airbase" or tuple(base.get("hex_key") or ()) != origin
                    or view.movement_window()[0] < unit.get("air_escape_until", 0)
                    or unit.get("mission") or unit["unit_id"] in spent or unit["unit_id"] in reserved):
                continue
            summer = summer_interceptions(view, origin, unit["unit_id"])
            if summer and summer[0] >= summer[1]:
                continue
            last = unit.get("last_air_mission") or {}
            if last.get("player_turn") == today and not (summer and last.get("kind") == "interception" and summer[0]):
                continue
            definition = definitions.get(unit["type_id"], {})
            if view.campaign_unit_side(definition) != side or view.campaign_control_issue(definition):
                continue
            if not air_supply_allows_mission(view.ground_supply_status(unit), "interception"):
                continue
            face = view.effective_unit_face(unit)
            ratings = definition.get("aircraft", {}).get(face, {})
            kind = (ratings.get("aircraft_type_code") or "").strip().upper()
            issue, water = floatplane_base(view, origin, ratings)
            if issue:
                continue
            if night and kind not in ("NF", "NHF"):
                continue
            if winter_air_issue(view, origin, definition, face) or winter_air_issue(view, self.target, definition, face):
                continue
            role = naval_air_role(view, unit, definition, face, assignments=assignments)
            if role != "ordinary":
                kind = definition.get("aircraft", {}).get(face, {}).get("aircraft_type_code", "") or ""
                if not (role in ("cooperation", "area_spotting") and airbase_attack and origin == self.target
                        and kind.strip().upper().startswith("F")):
                    continue
            limit = day_interception_range(definition, face)
            if limit is not None:
                limit = opening.intercept_limit(unit, definition, limit)
            if limit is None or airbase_access_issue(view, origin, side,
                                                   facility=base.get("facility"), water=water):
                continue
            if origin != self.target and restricted_base(timing, origin):
                continue
            if origin not in ready_by_base:
                saved = AirReadiness(view, origin).saved(side) if mission.friendly_owned(origin, side) else None
                ready_by_base[origin] = {row["unit_id"]: to_fraction(row["wings"]) for row in (saved or {}).get("aircraft", ())}
            reviewed = ready_by_base[origin].get(unit["unit_id"])
            wings = aircraft_wing_size(definition, face)
            if reviewed == wings or (summer and summer[0] and reviewed and wings and 0 < wings < reviewed):
                try:
                    mission.check_launch_capacity(origin, side, [unit["unit_id"]])
                except ValueError:
                    continue
                fighters.setdefault(origin, []).append((unit["unit_id"], unit["name"], limit))
        found = []
        for origin, group in fighters.items():
            for uid, name, limit in group:
                distance = (0 if origin == self.target else mission.flight_distances(
                    origin, [self.target], limit, (view.units[uid],)).get(self.target))
                if distance is not None:
                    found.append((uid, name, origin, distance, limit) if include_ids else (name, origin, distance, limit))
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
            descriptors = definition.get("faces", {}).get(face, {}).get("descriptors") or ()
            if "Heavy" in kind or "Heavy" in descriptors or "Positional" in kind or "Static" in kind:
                continue
            try:
                rating = data.get("antiaircraft")
                if data.get("format") == "Coastal defense":
                    level = to_fraction(data.get("cd_level"))
                    if level < 1 or level.denominator != 1:
                        continue
                    rating = str(max(1, level / 2))
                rating = supplied_ground_aa(rating, view.ground_supply_status(unit))
            except ValueError:
                continue
            total += rating
        return floor_whole(total)

    def u3_aircraft(self, side):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        return {uid: unit["name"] for uid, unit in view.units.items()
                if (definition := definitions.get(unit["type_id"], {})).get("counter_category") == "Air unit"
                and definition.get("review_status") == "Verified" and unit["hex_key"] is not None
                and view.campaign_unit_side(definition) == side and view.ground_supply_status(unit) == "U3"}

    def roll(self, side, strength, modifier, ruling, *, manual_faces=None, air_to_air=False, soviet_role=None,
             printed_acev=None, u3_firing=None, u3_opposing=None):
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
        if u3_firing is not None or u3_opposing is not None:
            if not air_to_air:
                raise ValueError("Use the U3 aircraft adjustment only for air-to-air combat.")
            adjustments = {}
            for role, item, allegiance in (("firing", u3_firing, side),
                                           ("opposing", u3_opposing, "allied" if side == "axis" else "axis")):
                if item is None:
                    continue
                uid, acev = item
                if uid not in self.u3_aircraft(allegiance) or type(acev) is not int:
                    raise ValueError("Select a U3 aircraft of the correct side and enter its ACEV.")
                if role == soviet_role:
                    if acev != printed_acev:
                        raise ValueError("Use the same ACEV for both adjustments to the Soviet aircraft.")
                    acev = review["soviet_acev"]["effective"]
                adjustments[role] = {"unit_id": uid, "acev": acev}
            review["u3_atac"] = {**adjustments, "base_modifier": modifier}
            modifier += u3_atac_modifier(*(adjustments.get(role, {}).get("acev") for role in ("firing", "opposing")))
        evaluator(strength, 1, modifier)
        roll = view.dice_service.roll("1D10", manual_faces=manual_faces, purpose=name)
        result = evaluator(strength, roll["value"], modifier)
        append_event(view.action_history, kind, {
            "site": list(self.target), "side": side, "player_turn": view.movement_window()[:2],
            strength_key: strength, "modifier": modifier, "roll": roll, "ruling": ruling.strip(), **result, **review,
        }, f"{name} at {view.mapped_hex_reference(self.target)} · {result['result']}")
        view.history_changed.emit()
        return result
