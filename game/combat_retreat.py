"""Staged ground retreats under R16a 5.A.8.c, 7.B.1.b.iii and 10.G.2."""

from collections import deque
from copy import deepcopy
from dataclasses import dataclass

from counters.counter_faces import flipped_instance, identified_face
from counters.counter_state import stack_ids
from game.sea_ice import reviewed_surface, sea_ice_conditions
from game.soviet_opening import campaign_stacking
from maps.mapping_fields import details_component_verified, reconcile_hexsides, terrain_component_verified
from rules.airborne import ground_airborne_markings
from rules.commando_retreat import ESCORT_ELIMINATIONS, escort_effect
from rules.movement import classify_ground_unit_movement, ground_unit_is_commando
from rules.sea_ice import FULL_ICE
from rules.national_operations import german_ground
from rules.soviet_special_units import is_dovator
from rules.terminal_supply import MOTORISED_QM_TYPES, QM_EMPLACEMENT, QM_RETREAT_UNEMPLACEMENT


@dataclass(frozen=True)
class RetreatChoice:
    destination: tuple | None
    effect: str
    continues: bool = False
    river_banks: tuple = ()


class CombatRetreatPlan:
    """Stage choices without moving any live counter until the entire DR is settled."""

    def __init__(self, view, attack_id, target, defender_side, definitions, defenders, *, result="DR", losses=None,
                 hold=False, ignore_zoi=(), allows_escorts=True):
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
        self.allows_escorts = allows_escorts
        self.escorts = []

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
        if self.attack_id is not None and definition.get("review_status") == "Verified" and kind == "River Quarter Master":
            emplaced = (ratings.get("printed_rating") or "").strip().upper() == "OP"
            if emplaced and (assignment.get("back_appearance") != "Printed image"
                             or other not in definition.get("ground", {})
                             or (definition.get("ground", {}).get(other, {}).get("printed_rating") or "").strip().upper() == "OP"):
                raise ValueError("Review the River Quartermaster's movement face before retreating (15.L.3.a).")
            return self.river_quartermaster_choices(unit, other if emplaced else face, emplaced)
        motor_qm = self.attack_id is not None and kind in MOTORISED_QM_TYPES
        unemplaces = motor_qm and (ratings.get("printed_rating") or "").strip().upper() == "OP"
        move_face = other if unemplaces else face
        if unemplaces and (assignment.get("back_appearance") != "Printed image"
                          or classify_ground_unit_movement(definition, active_face=move_face)["status"] != "allowed"):
            raise ValueError("Review the Quartermaster’s printed movement face before retreating (15.L.2.a).")
        faces = definition.get("faces", {})
        commando = ground_unit_is_commando(*ground_airborne_markings(definition, face))
        german = german_ground(definition)
        ignores_axis_zoi = self.side == "allied" and is_dovator(definition)
        can_reduce = (not motor_qm and assignment.get("back_appearance") == "Printed image"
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
            contested = False
            if key not in context["ezoi"]:
                if motor_qm:
                    context["ezoi"][key], contested = self.view.hex_zoi_contest(key, self.side, units=zoi_units)
                else:
                    context["ezoi"][key] = (
                        self.view.get_hex_ezoi_level(key, self.side, units=zoi_units) if "zoi_units" in context
                        else self.view.get_hex_ezoi_level(key, self.side)
                    )
            level = context["ezoi"][key]
            if motor_qm and level == "Unknown":
                uncertain = True
                continue
            commando_exception = not motor_qm and commando and empty and level in ("Reduced", "Full")
            german_exception = not motor_qm and german and empty and level == "Reduced"
            enemy_zoi = level != "None" and not (contested or commando_exception or german_exception or ignores_axis_zoi)
            if enemy_zoi and (motor_qm or not allow_ezoi):
                continue
            step_context = {**context, "ignore_zoi_cost": True} if commando_exception or german_exception else context
            if ice.get(origin) in FULL_ICE:
                if reviewed_surface(self.view, key) not in ("Land", "Mixed land/water"):
                    continue
                step_context = {**step_context, "sea_ice_crossing": True, "landing_from_sea_ice": ice.get(key) == "coastal"}
            cost, _, reason = self.view.movement_edge_cost({**unit, "active_face": move_face}, origin, key, side, step_context)
            if cost is None:
                uncertain |= not reason.startswith("Cannot enter hex:")
                continue
            stacking = self.stacking(unit, key, move_face)
            if stacking == "insufficient_information":
                uncertain = True
                continue
            overstacked = stacking == "prohibited"
            # R16a 10.G.2.a.ii ranks the destination before applying losses.
            rank = 2 * (enemy_zoi or contested) + overstacked
            if enemy_zoi and (not can_reduce or ice.get(origin) in FULL_ICE or "enemy ZOI reduction" in self.effects[uid]):
                candidates.append((rank, RetreatChoice(key, "enemy ZOI elimination")))
                continue
            if enemy_zoi:
                still_overstacked = overstacked and self.stacking(unit, key, other) != "allowed"
                candidates.append((rank, RetreatChoice(key, "enemy ZOI reduction", still_overstacked)))
            else:
                effect = "commando retreat" if commando_exception else "retreat"
                if unemplaces:
                    effect = QM_RETREAT_UNEMPLACEMENT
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

    def river_quartermaster_choices(self, unit, face, emplaced):
        from game.water_transport import WaterRoutes

        view, origin = self.view, unit["hex_key"]
        routes = WaterRoutes(view)
        enemies = view.enemy_ground_hexes(self.side, self.definitions, units=self.units)
        choices, bank_access = {}, {}
        effect = QM_RETREAT_UNEMPLACEMENT if emplaced else "retreat"
        pending = deque([(origin, None, ())])
        visited = set()
        uncertain = False
        while pending:
            bank, incoming, path = pending.popleft()
            neighbors = routes.rail.neighbors(bank)
            for site, direction in sorted(neighbors.items()):
                if incoming is not None and (direction - neighbors[incoming]) % 6 not in (1, 5):
                    continue
                if site == origin or site in path or (bank, site) in visited or site in enemies:
                    continue
                owner = view.hexes.get(site, {}).get("owner_side")
                if owner in ("allied", "axis") and owner != self.side:
                    continue
                water, navigation = routes.river_edge(bank, site)
                if water is None:
                    sides = []
                    for a, b in ((bank, site), (site, bank)):
                        props = view.map_definitions.get(a, {})
                        opposite = routes.rail.neighbors(a).get(b)
                        sides.append(props.get("hexsides", {}).get(str(opposite), {}) if details_component_verified(props) else {})
                    edge, _ = reconcile_hexsides(*sides, fields=("waterway",))
                    uncertain |= "waterway" not in edge
                    continue
                if navigation == "Not navigable":
                    continue
                if site not in bank_access:
                    bank_access[site] = view.get_hex_ezoi_level(site, self.side, units=self.units)
                if bank_access[site] in ("Reduced", "Full"):
                    continue
                weather = [view.evaluate_hex_weather(key) for key in (bank, site)]
                if any(item["status"] == "allowed" and item["value"]["frozen_tier"] >= 2 for item in weather):
                    continue
                if (owner != self.side or bank_access[site] == "Unknown" or navigation != "Navigable"
                        or any(item["status"] != "allowed" for item in weather)
                        or any(not terrain_component_verified(view.map_definitions.get(key, {}))
                               or view.map_definitions.get(key, {}).get("surface") not in ("Land", "Mixed land/water")
                               for key in (bank, site))):
                    uncertain = True
                    continue
                visited.add((bank, site))
                banks = (*path, site)
                pending.append((site, bank, banks))
                if site not in choices and routes.port(site):
                    stacking = self.stacking(unit, site, face)
                    if stacking == "allowed":
                        choices[site] = RetreatChoice(site, effect, river_banks=path)
                    uncertain |= stacking == "insufficient_information"
                uncertain |= not details_component_verified(view.map_definitions.get(site, {}))
        if not choices:
            if uncertain:
                raise ValueError("No friendly port has a verified open river retreat. Review unresolved routes under 15.L.3.a.")
            return [RetreatChoice(None, "no legal retreat")]
        return list(choices.values())

    def choose(self, uid, choice, *, allow_ezoi=False):
        if choice not in self.choices(uid, allow_ezoi=allow_ezoi):
            raise ValueError("Choose an available destination with the required retreat priority.")
        unit = self.units[uid]
        if choice.effect in ("enemy ZOI reduction", "stacking reduction", QM_RETREAT_UNEMPLACEMENT):
            unit, _ = flipped_instance(unit, self.view.counter_project_dir)
        else:
            unit = unit.copy()
        if choice.destination is not None:
            self.paths[uid].extend(choice.river_banks)
            self.paths[uid].append(choice.destination)
        if choice.effect in ("no legal retreat", "enemy ZOI elimination"):
            self.units.pop(uid)
        else:
            unit["hex_key"] = choice.destination
            unit.pop(QM_EMPLACEMENT, None)
            unit["stack_order"] = max((self.units[other]["stack_order"]
                                       for other in stack_ids(self.units, choice.destination)), default=-1) + 1
            self.units[uid] = unit
        self.effects[uid].append(choice.effect)
        self.effects[uid].extend("retreat" for _ in choice.river_banks)
        self.current = uid if choice.continues else None
        if not choice.continues:
            self.pending.remove(uid)

    def escort_members(self, leader):
        if not self.allows_escorts or leader not in self.pending or self.current is not None:
            return ()
        unit = self.units[leader]
        if not self._is_commando(unit):
            return ()
        return tuple(uid for uid in self.pending if uid != leader and self.units[uid]["hex_key"] == unit["hex_key"]
                     and not self._is_commando(self.units[uid]))

    def _is_commando(self, unit):
        definition = self.definitions.get(unit["type_id"], {})
        try:
            face = identified_face(unit, unit.get("face_assignment") or definition, self.view.counter_project_dir)
        except ValueError:
            return False
        return ground_unit_is_commando(*ground_airborne_markings(definition, face))

    def escort_destinations(self, leader, members):
        available = self.escort_members(leader)
        if not members or len(set(members)) != len(members) or not set(members).issubset(available):
            raise ValueError("Choose counters still retreating with this commando in the same hex.")
        moving = [leader, *members]
        origin = self.units[leader]["hex_key"]
        faces = {}
        for uid in moving:
            unit = self.units[uid]
            definition = self.definitions[unit["type_id"]]
            face = identified_face(unit, unit.get("face_assignment") or definition, self.view.counter_project_dir)
            kind, _ = ground_airborne_markings(definition, face)
            if self.attack_id is not None and kind in MOTORISED_QM_TYPES | {"River Quarter Master"}:
                return ()
            if (not kind or kind == "Fortified Region (UR)"
                    or definition.get("ground", {}).get(face, {}).get("format") == "Coastal defense"):
                raise ValueError("All escorted counters need verified, mobile ground faces.")
            faces[uid] = face

        ice = sea_ice_conditions(self.view, self.turn["game_turn"])
        zoi_units = {uid: unit for uid, unit in self.units.items() if uid not in self.ignore_zoi}
        context = {"definitions": self.definitions, "mode": "Tactical", "ezoi": {}, "unit_side": self.side,
                   "retreat_check": True, "ignore_zoi_cost": True,
                   "enemy_ground_hexes": self.view.enemy_ground_hexes(self.side, self.definitions, units=self.units)}
        # 10.G.2.a gives retreats outside EZOI priority, even if stacking forces a second step.
        for uid in moving:
            if any(choice.destination is not None
                   and self.view.get_hex_ezoi_level(choice.destination, self.side, units=zoi_units) == "None"
                   for choice in self.choices(uid)):
                return ()
        destinations = []
        for site, side in self.view.movement_neighbors(origin, {}):
            if any(site in self.paths[uid] for uid in moving):
                continue
            if self.view.get_hex_ezoi_level(site, self.side, units=zoi_units) not in ("Reduced", "Full"):
                continue
            edge = self.view.map_definitions.get(origin, {}).get("hexsides", {}).get(str(side), {})
            if edge.get("navigable_straight") == "Present":
                if not any((segment["type"].endswith("RR") or segment["type"].endswith("Road"))
                           and {segment["source_key"], segment["target_key"]} == {origin, site}
                           for segment in self.view.transport_segments.values()):
                    continue
            step = context.copy()
            if ice.get(origin) in FULL_ICE:
                if reviewed_surface(self.view, site) not in ("Land", "Mixed land/water"):
                    continue
                step.update(sea_ice_crossing=True, landing_from_sea_ice=ice.get(site) == "coastal")
            if any(self.view.movement_edge_cost({**self.units[uid], "active_face": faces[uid]}, origin, site, side, step)[0]
                   is None for uid in moving):
                continue
            entries = []
            for uid in (*stack_ids(self.units, site), *moving):
                unit = self.units[uid]
                definition = self.definitions.get(unit["type_id"], {})
                category = definition.get("counter_category")
                if category == "Marker":
                    continue
                if self.view.campaign_unit_side(definition, unit) != self.side:
                    break
                if category in ("Air unit", "Naval unit"):
                    continue
                face = faces.get(uid) or identified_face(unit, unit.get("face_assignment") or definition,
                                                         self.view.counter_project_dir)
                entries.append({"definition": definition, "active_face": face})
            else:
                if campaign_stacking(self.view, self.view.map_definitions.get(site), entries)["status"] == "allowed":
                    destinations.append(site)
        return tuple(destinations)

    def stage_escort(self, leader, members, destination, *, manual_faces=None):
        if destination not in self.escort_destinations(leader, members):
            raise ValueError("Choose a legal escorted retreat within stacking and clear of enemy occupants.")
        origin = self.units[leader]["hex_key"]
        lead = self.units[leader]
        definition = self.definitions[lead["type_id"]]
        face = identified_face(lead, lead.get("face_assignment") or definition, self.view.counter_project_dir)
        points = self.view.combat_stacking_points(definition, face, lead["name"])
        staged = {leader: ("commando escort", lead)}
        rolls = {}
        for uid in members:
            unit = self.units[uid]
            definition = self.definitions[unit["type_id"]]
            assignment = unit.get("face_assignment") or definition
            face = identified_face(unit, assignment, self.view.counter_project_dir)
            other = "back" if face == "front" else "front"
            faces = definition.get("faces", {})
            can_reduce = (assignment.get("back_appearance") == "Printed image"
                          and faces.get(face, {}).get("status") == "Full strength"
                          and faces.get(other, {}).get("status") == "Reduced")
            roll = self.view.dice_service.roll("1D10", manual_faces=(manual_faces or {}).get(uid),
                                              purpose="Commando-assisted retreat")
            effect = escort_effect(roll, points, can_reduce)
            after = flipped_instance(unit, self.view.counter_project_dir)[0] if effect == "escort reduction" else unit
            staged[uid] = (effect, after)
            rolls[uid] = {"roll": roll, "can_reduce": can_reduce, "effect": effect}
        order = max((self.units[uid]["stack_order"] for uid in stack_ids(self.units, destination)), default=-1)
        for uid, (effect, after) in staged.items():
            self.paths[uid].append(destination)
            self.effects[uid].append(effect)
            if effect in ESCORT_ELIMINATIONS:
                del self.units[uid]
            else:
                order += 1
                self.units[uid] = {**after, "hex_key": destination, "stack_order": order}
            self.pending.remove(uid)
        self.escorts.append({"leader": leader, "origin": origin, "destination": destination,
                             "commando_sp": str(points), "members": rolls})
        return rolls
