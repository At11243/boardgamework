"""Staged ground retreats under R16a 5.A.8.c, 7.B.1.b.iii and 10.G.2."""

from copy import deepcopy
from dataclasses import dataclass

from counters.counter_faces import flipped_instance, identified_face
from counters.counter_state import stack_ids
from game.sea_ice import reviewed_surface, sea_ice_conditions
from game.soviet_opening import campaign_stacking
from rules.airborne import ground_airborne_markings
from rules.movement import ground_unit_is_commando
from rules.sea_ice import FULL_ICE
from rules.national_operations import german_ground
from rules.soviet_special_units import is_dovator


@dataclass(frozen=True)
class RetreatChoice:
    destination: tuple | None
    effect: str
    continues: bool = False


class CombatRetreatPlan:
    """Stage choices without moving any live counter until the entire DR is settled."""

    def __init__(self, view, attack_id, target, defender_side, definitions, defenders, *, result="DR", losses=None,
                 hold=False, ignore_zoi=()):
        self.view = view
        self.attack_id = attack_id
        self.target = target
        self.side = defender_side
        self.definitions = definitions
        self.turn = deepcopy(view.turn_state)
        self.original = deepcopy(view.units)
        self.units = self.original.copy()
        self.result = result
        self.hold = hold
        self.advance_allowed = not hold
        self.losses = losses
        self.initial_eliminations_staged = False
        if losses is not None:
            for change in losses["counter_changes"]:
                if change["after"] is None:
                    self.units.pop(change["unit_id"])
                else:
                    self.units[change["unit_id"]] = change["after"]
        self.pending = list(defenders)
        self.current = None
        self.paths = {uid: [self.original[uid]["hex_key"]] for uid in defenders}
        self.effects = {uid: [] for uid in defenders}
        self.ignore_zoi = set(ignore_zoi)

    def clears_organic_defence(self):
        decisive = getattr(self, "decisive", None)
        return (decisive["loss_side"] == "defender" or decisive.get("defender_retires", False)
                if decisive is not None else not self.hold)

    def stacking(self, unit, destination, face=None):
        entries = []
        for uid in stack_ids(self.units, destination) + [unit["unit_id"]]:
            resident = self.units[uid]
            definition = self.definitions.get(resident["type_id"], {})
            if definition.get("counter_category") in ("Air unit", "Naval unit", "Marker"):
                continue
            active = (face if uid == unit["unit_id"] else None) or identified_face(
                resident, resident.get("face_assignment") or definition, self.view.counter_project_dir,
            )
            entries.append({"definition": definition, "active_face": active})
        return campaign_stacking(self.view, self.view.map_definitions.get(destination), entries)["status"]

    def choices(self, uid, *, allow_ezoi=False):
        if uid not in self.pending or self.current not in (None, uid):
            raise ValueError("Finish the current counter’s retreat before choosing another counter.")
        unit = self.units[uid]
        origin = unit["hex_key"]
        definition = self.definitions[unit["type_id"]]
        assignment = unit.get("face_assignment") or definition
        face = identified_face(unit, assignment, self.view.counter_project_dir)
        ratings = definition.get("ground", {}).get(face, {})
        kind = ratings.get("unit_type_override") or definition.get("unit_type")
        if definition.get("review_status") == "Verified" and (kind == "Fortified Region (UR)"
                                                               or ratings.get("format") == "Coastal defense"):
            return [RetreatChoice(None, "no legal retreat")]
        other = "back" if face == "front" else "front"
        faces = definition.get("faces", {})
        commando = ground_unit_is_commando(*ground_airborne_markings(definition, face))
        german = german_ground(definition)
        ignores_axis_zoi = self.side == "allied" and is_dovator(definition)
        can_reduce = (assignment.get("back_appearance") == "Printed image"
                      and faces.get(face, {}).get("status") == "Full strength"
                      and faces.get(other, {}).get("status") == "Reduced")
        candidates = []
        uncertain = False
        context = {"definitions": self.definitions, "mode": "Tactical", "ezoi": {}, "unit_side": self.side,
                   "retreat_check": True}
        zoi_units = self.units
        ice = sea_ice_conditions(self.view, self.turn["game_turn"])
        if self.losses is not None or self.ignore_zoi or self.result in ("AE", "EX", "HX", "DE", "DA"):
            context["enemy_ground_hexes"] = self.view.enemy_ground_hexes(self.side, self.definitions, units=self.units)
            zoi_units = {uid: unit for uid, unit in self.units.items() if uid not in self.ignore_zoi} if self.ignore_zoi else self.units
            context["zoi_units"] = zoi_units
        for key, side in self.view.movement_neighbors(origin, {}):
            if key in self.paths[uid]:
                continue
            edge = self.view.map_definitions.get(origin, {}).get("hexsides", {}).get(str(side), {})
            if edge.get("navigable_straight") == "Present":
                connecting = [segment["type"] for segment in self.view.transport_segments.values()
                              if {segment["source_key"], segment["target_key"]} == {origin, key}]
                # 7.F.5-6: a road/rail bridge can carry an ordinary land retreat;
                # ferry embarkation or rail entrainment is a separate movement operation.
                if not any(kind.endswith("RR") or kind.endswith("Road") for kind in connecting):
                    continue
            residents = stack_ids(self.units, key)
            empty = all(
                self.definitions.get(self.units[resident_id]["type_id"], {}).get("counter_category") == "Marker"
                for resident_id in residents
            )
            for resident_id in residents:
                resident = self.units[resident_id]
                resident_def = self.definitions.get(resident["type_id"], {})
                category = resident_def.get("counter_category")
                if (category in (None, "Unknown")
                        or category == "Ground unit" and self.view.campaign_unit_side(resident_def) is None):
                    uncertain = True
                    break
            else:
                resident_id = None
            if resident_id is not None:
                continue
            if key not in context["ezoi"]:
                context["ezoi"][key] = (
                    self.view.get_hex_ezoi_level(key, self.side, units=zoi_units) if "zoi_units" in context
                    else self.view.get_hex_ezoi_level(key, self.side)
                )
            level = context["ezoi"][key]
            commando_exception = commando and empty and level in ("Reduced", "Full")
            german_exception = german and empty and level == "Reduced"
            enemy_zoi = level != "None" and not (commando_exception or german_exception or ignores_axis_zoi)
            if enemy_zoi and not allow_ezoi:
                continue
            step_context = {**context, "ignore_zoi_cost": True} if commando_exception or german_exception else context
            if ice.get(origin) in FULL_ICE:
                if reviewed_surface(self.view, key) not in ("Land", "Mixed land/water"):
                    continue
                step_context = {**step_context, "sea_ice_crossing": True, "landing_from_sea_ice": ice.get(key) == "coastal"}
            cost, _, reason = self.view.movement_edge_cost({**unit, "active_face": face}, origin, key, side, step_context)
            if cost is None:
                uncertain |= not reason.startswith("Cannot enter hex:")
                continue
            stacking = self.stacking(unit, key)
            if stacking == "insufficient_information":
                uncertain = True
                continue
            overstacked = stacking == "prohibited"
            # R16a 10.G.2.a.ii ranks the destination before applying losses.
            rank = 2 * enemy_zoi + overstacked
            if enemy_zoi and (not can_reduce or ice.get(origin) in FULL_ICE or "enemy ZOI reduction" in self.effects[uid]):
                candidates.append((rank, RetreatChoice(key, "enemy ZOI elimination")))
                continue
            if enemy_zoi:
                still_overstacked = overstacked and self.stacking(unit, key, other) != "allowed"
                candidates.append((rank, RetreatChoice(key, "enemy ZOI reduction", still_overstacked)))
            else:
                effect = "commando retreat" if commando_exception else "retreat"
                candidates.append((rank, RetreatChoice(key, effect, overstacked)))
                if overstacked and can_reduce and self.stacking(unit, key, other) == "allowed":
                    candidates.append((rank, RetreatChoice(key, "stacking reduction")))
        if not candidates:
            if uncertain:
                raise ValueError("A retreat route has unresolved terrain or stacking. Adjudicate it using Record Manual Outcome.")
            return [RetreatChoice(None, "no legal retreat")]
        best = min(rank for rank, _ in candidates)
        if best and uncertain:
            raise ValueError("An unverified hex could have retreat priority. Adjudicate it using Record Manual Outcome.")
        return [choice for rank, choice in candidates if rank == best]

    def choose(self, uid, choice, *, allow_ezoi=False):
        if choice not in self.choices(uid, allow_ezoi=allow_ezoi):
            raise ValueError("Choose an available destination with the required retreat priority.")
        unit = self.units[uid]
        if choice.effect in ("enemy ZOI reduction", "stacking reduction"):
            unit, _ = flipped_instance(unit, self.view.counter_project_dir)
        else:
            unit = unit.copy()
        if choice.destination is not None:
            self.paths[uid].append(choice.destination)
        if choice.effect in ("no legal retreat", "enemy ZOI elimination"):
            self.units.pop(uid)
        else:
            unit["hex_key"] = choice.destination
            unit["stack_order"] = max((self.units[other]["stack_order"]
                                       for other in stack_ids(self.units, choice.destination)), default=-1) + 1
            self.units[uid] = unit
        self.effects[uid].append(choice.effect)
        self.current = uid if choice.continues else None
        if not choice.continues:
            self.pending.remove(uid)
