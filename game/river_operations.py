"""Resolve reviewed river operations without changing counter definitions."""

from counters.counter_faces import face_pixmap
from counters.counter_state import stack_ids
from game.action_history import append_event, counter_changes
from game.naval_routes import naval_route_state
from game.naval_transit import NavalTransit
from game.river_battle import river_ship
from game.river_movement import inland_river_waterway, river_bank_blocked, river_stack_points
from game.water_transport import WaterRoutes
from rules.foundations import to_fraction
from rules.naval_combat import HIT_POINTS, damage_adjusted_gunnery
from rules.naval_service import MAGAZINE_CHARGES
from rules.naval_task_groups import fuel_available, with_fuel
from rules.opening_setup import RIVER_UNIT_TYPES
from rules.river_battle import RIVER_GROUND_HITS, RIVER_REPAIR_PHASE, flotilla_capacity, river_defence
from rules.river_cargo import cargo_manifest
from rules.river_movement import RIVER_MOVE, RIVER_MOVEMENT_PHASE
from rules.river_operations import (RIVER_OPERATION, RSP_POOL, remaining_river_craft, river_gunnery,
                                   surviving_river_cargo, surface_after_river_fire)
from rules.turn_sequence import non_phasing_side, phasing_side


class RiverOperations:
    def __init__(self, view):
        if not view.board_records or view.history_blocked():
            raise ValueError("Open the campaign and finish any active map edits.")
        self.view = view
        self.window = view.movement_window()
        self.phasing = phasing_side(view.turn_state)
        self.definitions = view.load_unit_definitions_lookup()
        self.routes = WaterRoutes(view)
        history = view.action_history
        self.entries = history["entries"][:history["cursor"]]

    def unit_info(self, uid, *, pooled=False):
        unit = self.view.units.get(uid)
        definition = self.definitions.get(unit["type_id"], {}) if unit else {}
        name = definition.get("unit_type")
        site = unit.get("hex_key") if unit else None
        is_pool = bool(pooled and unit and site is None and unit.get("off_map_location", {}).get("id") == RSP_POOL)
        if not is_pool and not river_ship(self.view, unit, definition):
            raise ValueError("Select a deployed, reviewed river craft or an eligible RSP replacement counter.")
        side = self.view.campaign_unit_side(definition)
        if side not in ("axis", "allied"):
            raise ValueError("Confirm the river craft's allegiance.")
        face = self.view.effective_unit_face(unit)
        printed = river_stack_points(definition, face)
        if not printed:
            raise ValueError("Verify the river craft's printed lift.")
        return unit, site, side, RIVER_UNIT_TYPES[name], printed

    def _stack_order(self, site):
        return max((self.view.units[uid]["stack_order"] for uid in stack_ids(self.view.units, site)), default=-1) + 1

    def _stacking(self, site, uid, side, points):
        for resident in stack_ids(self.view.units, site):
            if resident == uid:
                continue
            unit = self.view.units[resident]
            definition = self.definitions.get(unit["type_id"], {})
            if definition.get("unit_type") in RIVER_UNIT_TYPES and self.view.campaign_unit_side(definition) == side:
                strength = river_stack_points(definition, self.view.effective_unit_face(unit), unit)
                if strength is None:
                    raise ValueError("Review the river craft already at this bank.")
                points += strength
        return points <= 5

    def _attack(self, site, side, attack_id=None):
        if self.window[2] != "combat_resolution" or side != non_phasing_side(self.view.turn_state):
            raise ValueError("Use the reviewed result of a ground attack during Combat Resolution.")
        attacks = [row["attack_id"] for row in self.view.turn_state["declared_attacks"]
                   if tuple(row["target_hex"]) == site and (attack_id is None or row["attack_id"] == attack_id)]
        if len(attacks) != 1:
            raise ValueError("Choose the river defender at the declared ground attack.")
        return attacks[0]

    def retreat(self, uid, path, *, ruling):
        unit, origin, side, code, printed = self.unit_info(uid)
        attack_id = self._attack(origin, side)
        path = [origin, *path]
        if len(path) < 2 or len(set(path)) != len(path):
            raise ValueError("Choose the successive river retreat banks without repeating a hex.")
        points = 1 if code == "RF" else printed - unit.get("nsp_losses", 0)
        for index, (start, end) in enumerate(zip(path, path[1:]), 1):
            edge = tuple(sorted((start, end)))
            inland_river_waterway(self.view, self.routes, edge, True, shoreline=True)
            previous = tuple(sorted((path[index - 2], start))) if index > 1 else None
            linked = (self.routes.linked_sides(previous, True) if previous else self.routes.river_sides(start, True))
            edges = set(linked)
            if edge not in edges:
                raise ValueError("Each retreat leg must continue along the same connected river.")
            if (river_bank_blocked(self.view, end, side, self.definitions)
                    or self.view.get_hex_ezoi_level(end, side) != "None"):
                raise ValueError("Review an enemy-controlled retreat result separately. This route needs open river banks outside enemy ZOI.")
            room = self._stacking(end, uid, side, points)
            if room != (index == len(path) - 1):
                raise ValueError("Stop at the first bank with stacking room and continue past an overstacked bank.")
            if not room:
                for alternative in edges:
                    if start not in alternative:
                        continue
                    bank = next(site for site in alternative if site != start)
                    if bank in path[:index] or self.view.get_hex_ezoi_level(bank, side) != "None":
                        continue
                    if self._stacking(bank, uid, side, points) and not river_bank_blocked(self.view, bank, side, self.definitions):
                        try:
                            inland_river_waterway(self.view, self.routes, alternative, True, shoreline=True)
                        except ValueError:
                            continue
                        raise ValueError("Retreat to an open river bank with stacking room before taking an overstacked route.")
        after = {**unit, "hex_key": path[-1], "stack_order": self._stack_order(path[-1])}
        return self._commit("retreat", uid, ruling, {uid: after}, attack_id=attack_id, side=side,
                            path=[list(site) for site in path])

    def force_entry(self, uid, target, *, ruling):
        unit, origin, side, code, printed = self.unit_info(uid)
        if self.window[2] == "combat_resolution":
            attack_id = self._attack(origin, side)
        elif self.window[2] == RIVER_MOVEMENT_PHASE and side == self.phasing:
            attack_id = None
        else:
            raise ValueError("Record forced entry in Ground Movement or in a declared ground battle.")
        inland_river_waterway(self.view, self.routes, tuple(sorted((origin, target))), True, shoreline=True)
        if not river_bank_blocked(self.view, target, side, self.definitions):
            raise ValueError("Forced-entry loss needs a bank occupied by a reviewed enemy ground defender.")
        changes = {}
        hull = self.hull_effect(uid, code, printed, 4 if code == "RF" else printed, changes)
        return self._commit("forced_entry", uid, ruling, changes, side=side, attack_id=attack_id,
                            target=list(target), hulls={uid: hull})

    def rsp_damage(self, uid, result, *, ruling):
        _, origin, side, code, printed = self.unit_info(uid)
        attack_id = self._attack(origin, side)
        if code != "RSP" or result not in RIVER_GROUND_HITS:
            raise ValueError("Choose a reviewed ground combat result for an RSP.")
        changes = {}
        hull = self.hull_effect(uid, code, printed, printed if result == "DE" else RIVER_GROUND_HITS[result], changes)
        return self._commit("rsp_damage", uid, ruling, changes, side=side, attack_id=attack_id, result=result,
                            hulls={uid: hull})

    def rebuild(self, uid, site, points, authority, *, ruling):
        unit, _, side, code, printed = self.unit_info(uid, pooled=True)
        if self.window[2] != RIVER_REPAIR_PHASE or side != self.phasing or code != "RSP":
            raise ValueError("Deploy new-build RSP lift in its owning Initial Administration.")
        if (self.view.hexes.get(site, {}).get("owner_side") != side or not self.routes.port(site)
                or not any(self.routes.river_sides(site, True)) or unit["hex_key"] not in (None, site)):
            raise ValueError("Use the reviewed friendly river shipyard named by the OB or arrival authority.")
        if (type(points) is not int or not 1 <= points <= unit.get("nsp_losses", 0) or not authority.strip()
                or not self._stacking(site, uid, side, printed - unit["nsp_losses"] + points)):
            raise ValueError("Record eligible replacement points, a unique arrival authority, and room at the shipyard.")
        after = {**unit, "hex_key": site, "stack_order": self._stack_order(site) if unit["hex_key"] is None else unit["stack_order"]}
        if unit["hex_key"] is None:
            after = self.view._ground_supply_assessment(after, "General")
        after.pop("off_map_location", None)
        after["nsp_losses"] -= points
        if not after["nsp_losses"]:
            after.pop("nsp_losses")
        return self._commit("rebuild", uid, ruling, {uid: after}, side=side, printed=printed,
                            points=points, authority=authority.strip())

    def _river_guns(self, uid, code, printed, coastal):
        unit = self.view.units[uid]
        if code == "RF":
            hits = unit.get("naval_hits", 0)
            gunnery, remaining = river_defence(code, hits), 4 - hits
        else:
            definition = self.definitions[unit["type_id"]]
            ratings = definition["naval"][self.view.effective_unit_face(unit)]
            rating = ratings.get("gunnery")
            if not coastal and rating in (None, "", "Unknown"):
                raise ValueError("Review the RSP's printed gunnery or confirm it has no gunnery.")
            gunnery = 0 if coastal or rating == "N/A" else to_fraction(rating)
            remaining = printed - unit.get("nsp_losses", 0)
        return {"code": code, "protection": 1, "gunnery": str(gunnery), "remaining": remaining}

    def _coastal_contact(self, river_uid, surface_uid):
        surface = self.view.units.get(surface_uid, {})
        group_id = surface.get("naval_task_group")
        transit = NavalTransit(self.view)
        group = transit.groups.states().get(group_id)
        if (not group or group["port"] or group_id in transit.groups.engagements()
                or surface_uid not in group["members"] or fuel_available(group) < 1
                or transit.groups.needs_emergency([self.view.units.get(ship) for ship in group["members"]])
                or transit.groups.group_side(group_id) != non_phasing_side(self.view.turn_state)):
            raise ValueError("Select a ready enemy surface ship at sea with fuel for the interception.")
        move = next((entry for entry in reversed(self.entries) if entry["kind"] == RIVER_MOVE
                     and entry["payload"]["unit_id"] == river_uid), None)
        if not move or move["payload"]["window"] != self.window:
            raise ValueError("Coastal interception requires a recorded sea reach this Ground Movement phase.")
        coastal = {tuple(step["bank"]) for step in move["payload"]["steps"] if step["waterway"] == "Partial Sea"}
        anchors, _ = naval_route_state(self.view)
        known = {str(zone).strip().casefold() for key in coastal
                 if (zone := anchors.get(key) or self.view.map_definitions.get(key, {}).get("sea_zone"))}
        if not coastal or known and group["zone"].strip().casefold() not in known:
            raise ValueError("The intercepting ship must be in the coastal zone traversed by the river craft.")
        for entry in self.entries[self.entries.index(move) + 1:]:
            payload = entry.get("payload") or {}
            if (isinstance(payload, dict) and (payload.get("carrier") == river_uid or payload.get("unit_id") == river_uid)
                    or any(change["unit_id"] == river_uid for change in counter_changes(entry))):
                raise ValueError("Resolve interception before using the river craft or discharging its cargo at the far bank.")
        unit_rating = transit.ship_ratings(group)[surface_uid]
        if unit_rating["ammo"] >= MAGAZINE_CHARGES:
            raise ValueError("The intercepting ship has no gunnery ammunition.")
        profile = transit.fire_profile(surface_uid, river_uid, self.definitions)
        strength = damage_adjusted_gunnery(profile, unit_rating["protection"])
        if profile["ngs_spent"]:
            strength *= to_fraction("1/5")
        if not strength:
            raise ValueError("The intercepting ship must have effective gunnery.")
        rating = {"code": unit_rating["code"], "protection": unit_rating["protection"], "gunnery": str(strength),
                  "remaining": HIT_POINTS[unit_rating["protection"] - 1] - unit_rating["hull_hits"]}
        return rating, {"group_id": group_id, "before_group": group, "coastal_leg": move["action_id"]}

    def engage(self, uid, opponent, *, coastal=False, modifiers=(0, 0), critical_drms=(0, 0), ruling):
        if self.window[2] != RIVER_MOVEMENT_PHASE or not ruling.strip():
            raise ValueError("Record the reviewed contact during the river craft's Ground Movement.")
        _, site, side, code, printed = self.unit_info(uid)
        if side != self.phasing:
            raise ValueError("Select the phasing river craft as the first participant.")
        group = {}
        if coastal:
            opposing, group = self._coastal_contact(uid, opponent)
        else:
            _, target, enemy, other_code, other_printed = self.unit_info(opponent)
            if enemy != non_phasing_side(self.view.turn_state):
                raise ValueError("Select an opposing river craft.")
            if site == target:
                if not any(self.routes.river_sides(site, True)):
                    raise ValueError("The contact must be on a reviewed river reach.")
            else:
                inland_river_waterway(self.view, self.routes, tuple(sorted((site, target))), True, shoreline=True)
            opposing = self._river_guns(opponent, other_code, other_printed, False)
        profiles = [self._river_guns(uid, code, printed, coastal), opposing]
        if not coastal and not to_fraction(profiles[0]["gunnery"]):
            raise ValueError("A river-vs-river naval engagement needs gunnery on the initiating craft.")
        participants = [uid, opponent]
        operation = "coastal" if coastal else "engage"
        if any(entry["kind"] == RIVER_OPERATION and entry["payload"]["operation"] == operation
               and entry["payload"]["window"] == self.window
               and set(entry["payload"]["participants"]) == set(participants)
               and entry["payload"].get("coastal_leg") == group.get("coastal_leg") for entry in self.entries):
            raise ValueError("This pair of craft has already resolved that river contact.")
        changes, hulls = {}, {}
        volleys = [river_gunnery(profile, profiles[1 - i], coastal and i == 1, modifiers[i], critical_drms[i],
                                 lambda purpose: self.view.dice_service.roll("1D10", purpose=purpose))
                   for i, profile in enumerate(profiles)]
        for i, actor in enumerate(participants):
            hits = volleys[1 - i]["hits"]
            if i == 1 and coastal:
                after = surface_after_river_fire(self.view.units[actor], opposing["protection"], hits, True)
                changes[actor] = after
                source = group["before_group"]
                after_group = with_fuel(source, fuel_available(source) - 1)
                if after is None:
                    after_group["members"] = [member for member in source["members"] if member != actor]
                group["after_group"] = after_group
            elif hits:
                rating = profiles[i]["code"]
                capacity = printed if i == 0 else other_printed
                hulls[actor] = self.hull_effect(actor, rating, capacity, hits, changes)
        return self._commit(operation, uid, ruling, changes, side=side,
                            participants=participants, profiles=profiles, volleys=volleys,
                            modifiers=list(modifiers), critical_drms=list(critical_drms), hulls=hulls, **group)

    def hull_effect(self, uid, code, printed, hits, changes, *, from_air=False):
        unit = self.view.units[uid]
        before = printed - unit.get("nsp_losses", 0) if code == "RSP" else flotilla_capacity(unit.get("naval_hits", 0))
        after = remaining_river_craft(unit, code, printed, hits, from_air=from_air)
        remaining = printed - after.get("nsp_losses", 0) if code == "RSP" else flotilla_capacity((after or {"naval_hits": 4})["naval_hits"])
        cargo = cargo_manifest(self.entries, uid)
        rolls = []

        def digit():
            roll = self.view.dice_service.roll("1D10", purpose="River cargo loss allocation")
            rolls.append(roll)
            return roll["faces"][0]

        survivors = surviving_river_cargo(cargo, before, hits, digit)
        losses = sorted(key for key in cargo.keys() - survivors.keys() if cargo[key].get("kind") != "stock")
        stock = {key: survivors.get(key) for key, item in cargo.items()
                 if item.get("kind") == "stock" and survivors.get(key) != item}
        changes[uid] = after
        changes.update(dict.fromkeys(losses))
        return dict(code=code, printed=printed, hits=hits, before_capacity=before, after_capacity=remaining,
                    cargo_rolls=rolls, cargo_losses=losses, **({"stock_losses": stock} if stock else {}))

    def _commit(self, operation, uid, ruling, changes, **facts):
        if not ruling.strip():
            raise ValueError("Record the operation and supporting rule, chart, or OB evidence.")
        snapshots = [{"unit_id": key, "before": self.view.units[key], "after": after}
                     for key, after in changes.items()]
        pictures = {key: face_pixmap(after, self.view.counter_project_dir) for key, after in changes.items()
                    if after and after["hex_key"] is not None}
        row = dict(operation=operation, unit_id=uid, window=self.window, ruling=ruling.strip(),
                   counter_changes=snapshots, **facts)
        append_event(self.view.action_history, RIVER_OPERATION, row, f"River operation · {operation.replace('_', ' ')}")
        self.view.apply_combat_counter_snapshots(snapshots, "after", pictures)
        self.view.stack_changed.emit()
        self.view.history_changed.emit()
        return row
