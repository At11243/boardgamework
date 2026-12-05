"""Engineering projects that change campaign facilities and transport."""
from fractions import Fraction
from math import floor

from counters.counter_faces import face_pixmap
from counters.counter_state import stack_ids
from game.action_history import append_event, counter_changes, ownership_changes
from game.airbases import AirbaseOperations
from game.field_fortifications import FieldWorks
from game.engineer_support import live_engineer_support
from game.naval_task_groups import NavalTaskGroups
from game.rail_work import RailNetwork
from game.sea_ice import sea_ice_conditions
from maps.mapping_fields import terrain_component_verified
from rules.airborne import glider_airstrip_face
from rules.air_replacements import SOVIET_AIR_PRODUCTION
from rules.engineering import (BRIDGE_EVENTS, BRIDGE_OPERATIONS, BRIDGE_SABOTAGE, ENGINEERING_EVENT, FACILITY_WORK, GROUND_WORK,
                               IMMEDIATE_BRIDGE_OPERATIONS, INDUSTRIAL_WORK, MP_CONSTRUCTION_OPERATIONS,
                               NAVAL_ENGINEERING_FACILITIES, PRINTED_ROADS, ROAD_STAGES, engineering_records,
                               engineering_bai_cost, factory_damage, facility_pending_repairs, naval_facility_works,
                               road_stage_cost, road_stages, work_rate)
from rules.foundations import to_fraction
from rules.movement import classify_ground_unit_movement
from rules.opening_setup import on_map_location_id, opening_movement_restriction
from rules.replacements import FACTORY_SRP_PRODUCTION
from rules.sides import nationality_key
from rules.soviet_rail import assigned_factory_engineers
from rules.turn_sequence import current_substep, non_phasing_side, phasing_side

CONSTRUCTION_KINDS = ("Construction Engineer", "Combat Engineer")


class EngineeringWork:
    def __init__(self, view):
        self.view = view
        self.site = view.selected_hex_key
        self.side = phasing_side(view.turn_state)
        self.window = view.movement_window()
        history = view.action_history
        self.entries = history["entries"][:history["cursor"]]
        self.rail = RailNetwork(view)

    def builders(self, sites, *, require_tactical=True, glider_engineers=()):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        reserved = assigned_factory_engineers(view.units)
        reserved.update(member["unit_id"] for row in live_engineer_support(view).values() for member in row["engineers"])
        already_built = FieldWorks(view).contributions_this_phase()
        result = {}
        for site in sites:
            for uid in stack_ids(view.units, site):
                unit = view.units[uid]
                definition = definitions.get(unit["type_id"], {})
                face = view.effective_unit_face(unit)
                kind = definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type")
                if (kind not in (*CONSTRUCTION_KINDS, "Railway Engineer", "Airbase Engineer", "Port Engineer")
                        or view.campaign_unit_side(definition) != self.side or unit.get("entrained")
                        or uid in reserved or (uid not in glider_engineers and view.overrun_movement_ended(unit))
                        or opening_movement_restriction(unit, view.turn_state)):
                    continue
                quote = classify_ground_unit_movement(definition, active_face=face)
                if quote["status"] != "allowed":
                    continue
                info = quote["value"]
                size = {"II": Fraction(1, 2), "III": 1, "X": 2}.get(info.get("unit_size_symbol"))
                allowance, mode = view.counter_movement_allowance(unit)
                if info.get("is_rail_only") and kind == "Railway Engineer":
                    allowance, mode = 6, "Tactical"
                printed = allowance if info.get("is_rail_only") else to_fraction(info["printed_ma"])
                available = min(printed - already_built[uid], allowance - view.movement_points_spent(unit))
                if mode == "Tactical" or not require_tactical:
                    result[uid] = (unit, kind, size, available)
        return result

    def glider_builders(self):
        """Find qualifying engineers still in their successful glider landing hex."""
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        moved = set()
        result = {}
        for entry in reversed(self.entries):
            row = entry.get("payload")
            if (entry["kind"] == "airborne_drop" and row.get("glider") and row["result"] == "normal"
                    and row["window"] == self.window and not row["occupied"] and tuple(row["site"]) == self.site):
                uid = row["counter_changes"][0]["unit_id"]
                unit = view.units.get(uid)
                if uid not in moved and unit and unit["hex_key"] == self.site:
                    if glider_airstrip_face(definitions.get(unit["type_id"], {}), view.effective_unit_face(unit)):
                        result[uid] = entry["action_id"]
            snapshots = (entry,) if entry["kind"] == "move" else counter_changes(entry)
            for change in snapshots:
                before, after = change.get("before"), change.get("after")
                if before is None or after is None or before.get("hex_key") != after.get("hex_key"):
                    moved.add(change["unit_id"])
        return result

    def historical_links(self, end):
        edge = {self.site, end}
        return [row["type"] for row in self.view.transport_segments.values()
                if {row["source_key"], row["target_key"]} == edge]

    def bridge(self, end):
        edge = {self.site, end}
        return next((row for row in reversed(list(engineering_records(self.entries)))
                     if row["operation"] in BRIDGE_EVENTS
                     and (row["operation"] != BRIDGE_SABOTAGE or row["success"])
                     and {tuple(row["site"]), tuple(row["end"])} == edge), None)

    def sabotage_bridge(self, end, uid, *, drm, ruling, manual_faces=None):
        """Roll for a Special Forces bridge attempt during the owning Combat Phase."""
        from game.soviet_special_operations import special_forces

        view = self.view
        site = self.site
        if (not view.board_records or view.history_blocked() or site not in view.hexes or end not in view.hexes
                or current_substep(view.turn_state)["phase"] != "Combat Phase"
                or not ruling.strip() or type(drm) is not int):
            raise ValueError("Select the bridge during the owning Combat Phase and review its Success Table DRM.")
        prior = self.bridge(end)
        if not prior or end not in self.rail.neighbors(site) or not self.rail.reviewed(site, end):
            raise ValueError("Record the condition of the reviewed bridge first.")
        if (prior["operation"] not in IMMEDIATE_BRIDGE_OPERATIONS and not self.rail.state.ready(prior)
                or self.rail.state.bridge_condition(prior) in ("destroyed", "soviet_major")):
            raise ValueError("Select an intact or damaged bridge without a deferred project.")
        unit = view.units.get(uid)
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {}) if unit else {}
        if (not unit or unit["hex_key"] not in (site, end) or view.counter_housed(unit) or unit.get("entrained")
                or view.campaign_unit_side(definition) != self.side or not special_forces(view, unit, definition)):
            raise ValueError("Select an available friendly Special Forces counter at either end of the bridge.")
        if any(row["operation"] == BRIDGE_SABOTAGE and row["window"][:2] == self.window[:2] and row["unit_id"] == uid
               and {tuple(row["site"]), tuple(row["end"])} == {site, end} for row in engineering_records(self.entries)):
            raise ValueError("This commando already attempted this bridge during this Combat Phase.")
        roll = view.dice_service.roll("1D10", manual_faces=manual_faces,
                                      purpose="Special Forces bridge sabotage (R16a 14.C.3.b, C16 p11)")
        success = roll["value"] + drm >= 7
        limit = 1 if prior["bridge_class"] == "minor" else 3
        payload = {
            "operation": BRIDGE_SABOTAGE, "site": list(site), "end": list(end), "side": self.side,
            "window": self.window, "unit_id": uid, "bridge_class": prior["bridge_class"],
            "rail_lines": prior["rail_lines"], "prior_hits": prior["hits"], "prior_connected": prior["connected"],
            "hits": limit if success else prior["hits"], "connected": not success and prior["connected"],
            "roll": roll, "drm": drm, "success": success, "ruling": ruling.strip(), "counter_changes": [],
        }
        outcome = "bridge destroyed" if success else "failed"
        append_event(view.action_history, ENGINEERING_EVENT, payload, f"{unit['name']} bridge sabotage · {outcome}")
        view.stack_changed.emit()
        view.history_changed.emit()
        return payload

    def perform(self, operation, contributions, *, ruling, end=None, stage=None, bridge_class=None, hits=0,
                connected=True, road_factors=None, reviewed_weather=None,
                axis_restricted=None, long_soviet_rebuild=False, manual_faces=None, bai_level=0, repair_hits=1,
                facility=None, capacity=None, factory_ids=(), labour=None, glider_strip=False, damage_type=None,
                river_qm=None):
        view, site = self.view, self.site
        from game.interdiction import local_level
        from rules.terminal_supply import river_qm_damage

        bai_level = local_level(view, site, bai_level)
        if operation == "demolish_bridge" and self.window[2] == "reaction_movement":
            self.side = non_phasing_side(view.turn_state)
        owner = view.hexes.get(site, {}).get("owner_side")
        if operation in ("record_naval_facility_hits", "record_port_hits") and owner in ("axis", "allied"):
            self.side = owner
        if operation == "build_airstrip" and glider_strip and site in view.hexes:
            control, claim = view.assess_hex_occupation(site)
            owner = control or claim or owner
        if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
                or owner != self.side or not ruling.strip()):
            raise ValueError("Select a friendly-owned hex and record the governing evidence.")
        review = operation in ("register_road", "review_bridge", "rebuild_bridge", "review_naval_facility",
                               "record_factory_hits", "record_naval_facility_hits", "record_port_hits")
        demolition_window = operation == "demolish_bridge" and self.window[2] in ("reaction_movement", "pursuit_movement")
        if not review and self.window[2] != GROUND_WORK and not demolition_window:
            raise ValueError("Commit engineer MPs during Ground Movement.")
        props = view.map_definitions.get(site, {})
        if not terrain_component_verified(props):
            raise ValueError("Review the site's terrain before engineering work.")
        effects = (view.evaluate_hex_weather(site).get("value") or {})
        weather = effects.get("weather") or (reviewed_weather or {}).get("weather")
        mud = effects.get("mud")
        if type(mud) is not bool:
            mud = (reviewed_weather or {}).get("mud")
        payload = {"operation": operation, "site": list(site), "side": self.side, "window": self.window,
                   "ruling": ruling.strip()}
        engineering_bai_cost(bai_level)
        sites = [site]
        edge_operation = operation in ("register_road", "upgrade_road", *BRIDGE_OPERATIONS)
        links = []
        if edge_operation:
            if end not in view.hexes or not self.rail.reviewed(site, end):
                raise ValueError("Select an adjoining hex with reviewed transport at both ends.")
            links = self.historical_links(end)
            payload["end"] = list(end)
        eligible, base, mud_exempt, flood = CONSTRUCTION_KINDS, 0, False, False
        changes = None
        ship_repair = None
        if operation in ("register_road", "upgrade_road"):
            printed = max((ROAD_STAGES.index("Tarmac Road" if kind == "Metalled Road" else kind)
                           for kind in set(links) & set(PRINTED_ROADS)), default=-1)
            if printed < 0 or stage not in ROAD_STAGES or ROAD_STAGES.index(stage) > printed:
                raise ValueError("Work only on a reviewed historical route and up to its printed road stage.")
            current = road_stages(self.entries).get(frozenset((site, end)))
            if operation == "register_road":
                if current:
                    raise ValueError("This route already has a recorded starting stage.")
            else:
                if current is None or ROAD_STAGES.index(stage) != ROAD_STAGES.index(current) + 1:
                    raise ValueError("Register the scenario's starting stage, then build one level at a time.")
                if view.hexes[end].get("owner_side") != self.side:
                    raise ValueError("Build roads between friendly-owned hexes.")
                if road_factors is None:
                    raise ValueError("Review the terrain, edge and bridge costs.")
                base = road_stage_cost(**road_factors)
                mud_exempt = True
            payload["stage"] = stage
        elif operation in BRIDGE_OPERATIONS:
            rail_lines = sorted(line for a, line in self.rail.links.get(site, ()) if a == end)
            if not rail_lines and not set(links) & (set(PRINTED_ROADS) - {"Track"}):
                raise ValueError("A reviewed bridge needs a road or railway connection other than a track.")
            if self.rail.crossing(site, end) not in ("river", "pending"):
                raise ValueError("Review the printed bridge and water crossing.")
            prior = self.bridge(end)
            if operation == "demolish_bridge":
                if prior is not None:
                    bridge_class = prior["bridge_class"]
                    condition = self.rail.state.bridge_condition(prior)
                    if condition in ("destroyed", "soviet_major"):
                        raise ValueError("This bridge is already destroyed.")
                bridge_class = self.bridge_class(end, bridge_class)
                hits, connected = (1 if bridge_class == "minor" else 3), False
                changes = self.demolish_bridge(end, contributions)
            elif operation != "review_bridge":
                if prior is None:
                    raise ValueError("Record the damaged bridge's starting condition first.")
                bridge_class, hits, connected = prior["bridge_class"], prior["hits"], prior["connected"]
                payload.update(prior_hits=hits, prior_connected=connected)
                if prior["operation"] not in IMMEDIATE_BRIDGE_OPERATIONS and not self.rail.state.ready(prior):
                    payload.update(available_hits=prior.get("available_hits", prior["prior_hits"]),
                                   available_connected=prior.get("available_connected", prior["prior_connected"]))
                sites.append(end)
                if operation == "repair_bridge":
                    if not hits:
                        raise ValueError("This bridge has no damage awaiting repair.")
                    if hits == 3:
                        raise ValueError("A destroyed major bridge needs a timed rebuild under 14.B.3.f or 7.F.5.g.i.")
                    base = 2 if bridge_class == "minor" else 12
                    hits -= 1
                    flood = bool(effects.get("flooding"))
                elif operation == "reconnect_bridge":
                    if hits or connected or not rail_lines:
                        raise ValueError("Reconnect an interrupted railway only after the structure is fully repaired.")
                    selected = [uid for uid, amount in contributions.items() if to_fraction(amount)]
                    if len(selected) != 1:
                        raise ValueError("One engineer spends 1 MP to reconnect the line.")
                    worker = self.builders(sites).get(selected[0])
                    if worker and worker[1] in CONSTRUCTION_KINDS and not any(
                        kind == "Railway Engineer" for _, kind, _, _ in self.builders(sites, require_tactical=False).values()
                    ):
                        if view.ground_supply_status(worker[0]) != "Offensive":
                            raise ValueError("Without a Railway Engineer, reconnection requires an engineer in Offensive Supply.")
                        eligible = CONSTRUCTION_KINDS
                        payload["roll"] = view.dice_service.roll("1D10", purpose="Rail bridge reconnection",
                                                                manual_faces=manual_faces)
                        connected = payload["roll"]["value"] >= 7
                    else:
                        eligible, connected = ("Railway Engineer",), True
                    base = 1
                else:
                    hits = self.rebuild(payload, prior, sites, contributions, long_soviet_rebuild)
            if operation == "review_bridge":
                bridge_class = self.bridge_class(end, bridge_class)
                if hits == 3 or bridge_class == "minor" and hits:
                    connected = False
            payload.update(bridge_class=bridge_class, hits=hits, connected=connected, rail_lines=rail_lines)
        elif operation in ("build_airfield", "build_airstrip"):
            if operation == "build_airstrip" and glider_strip:
                builders = self.glider_builders()
                assigned = [uid for uid, amount in contributions.items() if to_fraction(amount)]
                if end is not None or len(assigned) != 1 or assigned[0] not in builders:
                    raise ValueError("Use one eligible combat engineer in its successful glider landing hex (R16a 7.G.9.c).")
                if set(props.get("terrain") or ()) & {"Mountain", "Mountains", "Desert Mountain"}:
                    raise ValueError("A glider-landing engineer cannot build an airstrip in mountainous terrain.")
                occupants = {}
                for unit in view.units.values():
                    occupants.setdefault(unit.get("hex_key"), []).append(unit)
                definitions = view.load_unit_definitions_lookup()
                enemy = "allied" if self.side == "axis" else "axis"
                if site in view.enemy_ground_hexes(self.side, definitions):
                    raise ValueError("Clear opposing ground counters from the landing hex before building this airstrip.")
                if view.projected_hex_zoi(site, enemy, None, (definitions, occupants), {}) != "None":
                    raise ValueError("Clear or review the enemy ZOI before building this airstrip.")
                payload["glider_landing"] = builders[assigned[0]]
            base, work_site = self.air_works(operation, payload, props, mud, axis_restricted, end)
            sites = [work_site]
        elif operation == "repair_airbase":
            previous = AirbaseOperations(view, site).initial()
            if (previous is None or previous["side"] != self.side or type(repair_hits) is not int
                    or not 1 <= repair_hits <= previous["hits"]):
                raise ValueError("Review a friendly airbase with an outstanding hit.")
            base = 1
            repairs = [*previous.get("engineering_repairs", []),
                       *({"window": self.window[:2], "side": self.side} for _ in range(repair_hits))]
            descriptor = previous.get("base") or self.base_descriptor()
            payload.update(before_base=previous, repair_hits=repair_hits, after_base={
                **previous, "base": descriptor, "hits": previous["hits"] - repair_hits, "engineering_repairs": repairs})
        elif operation == "demolish_port":
            if not NavalTaskGroups(view).verified_port(site, self.side):
                raise ValueError("Select a verified friendly port to demolish.")
            eligible, base, mud_exempt = ("Construction Engineer",), 4, True
        elif operation == "record_port_hits":
            if not NavalTaskGroups(view).verified_port(site, self.side):
                raise ValueError("Choose the verified port that took the resolved bombardment hits.")
            payload["port_hits"] = hits
        elif operation == "repair_river_qm":
            target = self.damaged_river_quartermasters().get(river_qm)
            if target is None or labour:
                raise ValueError("Choose a damaged friendly River Quartermaster and construction-capable engineers at its hex.")
            before, printed = target
            ship_repair = {"unit_id": river_qm, "before": before, "after": river_qm_damage(before, printed, -1)}
            payload["rqm_capacity"] = str(printed)
        elif operation in FACILITY_WORK:
            if (facility not in NAVAL_ENGINEERING_FACILITIES or not NavalTaskGroups(view).verified_port(site, self.side)
                    or (props.get("port") or {}).get("facilities") != "Present"):
                raise ValueError("Review the printed facility at a verified friendly port.")
            payload["facility"] = facility
            if operation == "review_naval_facility":
                payload.update(capacity=list(capacity or ()), facility_hits=hits)
            elif operation == "record_naval_facility_hits":
                payload["facility_hits"] = hits
            elif operation == "demolish_naval_facility":
                eligible, base, mud_exempt = ("Construction Engineer",), 4, True
            else:
                state = naval_facility_works(self.entries).get((site, facility))
                outstanding = [kind for kind, amount in facility_pending_repairs(state).items() if amount] if state else []
                if damage_type is None and len(outstanding) == 1:
                    damage_type = outstanding[0]
                if damage_type not in outstanding:
                    raise ValueError("Choose an outstanding bombing or ordinary facility hit to repair.")
                payload["damage_type"] = damage_type
                base = 8 if facility in ("Shipyard", "Shipbuilding centre") else 6
                mud_exempt = True
        elif operation in INDUSTRIAL_WORK:
            payload["factory_ids"] = list(factory_ids)
            if not factory_ids or len(set(factory_ids)) != len(factory_ids) or any(
                    uid not in self.local_factories() for uid in factory_ids):
                raise ValueError("Select the verified on-map factory or factories in this hex.")
            if review:
                payload["factory_hits"] = hits
            else:
                changes = self.factory_repairs(payload, contributions)
        else:
            raise ValueError("Select a supported engineering operation.")
        if review:
            changes = []
        elif changes is None:
            construction = operation in MP_CONSTRUCTION_OPERATIONS
            freezing_turns = effects.get("consecutive_freezing") if construction else None
            if freezing_turns is not None:
                payload["construction_freezing_turns"] = freezing_turns
            changes = self.fund(contributions, sites, eligible, base, weather, mud, construction=construction,
                                mud_exempt=mud_exempt, flood=flood, freezing=(freezing_turns or 0) >= 3,
                                fixed_rate={"reconnect_bridge": 1, "repair_river_qm": 6}.get(operation), bai_level=bai_level,
                                projects=payload.get("repair_hits", 1), labour=labour,
                                glider_engineers=assigned if "glider_landing" in payload else ())
            payload["bai_level"] = bai_level
            if labour:
                payload["labour"] = labour
        if ship_repair:
            changes.append(ship_repair)
        payload["counter_changes"] = changes
        pixmaps = {row["unit_id"]: face_pixmap(row["after"], view.counter_project_dir) for row in changes}
        append_event(view.action_history, ENGINEERING_EVENT, payload,
                     f"{operation.replace('_', ' ').capitalize()} · {view.mapped_hex_reference(site)}")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()

    def damaged_river_quartermasters(self):
        from rules.terminal_supply import river_qm_faces, river_qm_hull_capacity

        view = self.view
        definitions = view.load_unit_definitions_lookup()
        candidates = {}
        for uid, unit in view.units.items():
            if unit["hex_key"] != self.site or not unit.get("river_qm_hits") or unit.get("entrained"):
                continue
            definition = definitions.get(unit["type_id"], {})
            if not river_qm_faces(definition) or view.campaign_unit_side(definition) != self.side:
                continue
            capacity = river_qm_hull_capacity(definition["ground"])
            if capacity:
                candidates[uid] = unit, capacity
        return candidates

    def local_factories(self):
        view = self.view
        if self.site not in view.hexes:
            return {}
        definitions = view.load_unit_definitions_lookup()
        return {uid: unit for uid in stack_ids(view.units, self.site) if
                not (unit := view.units[uid]).get("entrained")
                and (definition := definitions.get(unit["type_id"], {})).get("review_status") == "Verified"
                and definition.get("unit_type") in ("Aircraft Factory", "Armour Factory", "Artillery Factory", "Artillery Arsenal")}

    def factory_repairs(self, payload, contributions):
        view = self.view
        workers = self.builders([self.site])
        selected = [uid for uid, value in contributions.items() if to_fraction(value)]
        if len(selected) != 1:
            raise ValueError("Assign one battalion, regiment, or brigade to spend its full movement for factory repair.")
        uid = selected[0]
        if uid not in workers:
            raise ValueError("Select an available construction-capable engineer in the factory hex.")
        unit, kind, size, available = workers[uid]
        definition = view.load_unit_definitions_lookup()[unit["type_id"]]
        rating = classify_ground_unit_movement(definition, active_face=view.effective_unit_face(unit))["value"]["printed_ma"]
        printed = to_fraction(rating)
        factories = payload["factory_ids"]
        if (kind not in CONSTRUCTION_KINDS or size is None or available < printed
                or view.movement_points_spent(unit) or len(factories) > size and len(factories) != 1):
            raise ValueError("Factory repair takes all printed MPs. A brigade may work on two co-located factories.")
        damage = factory_damage(self.entries)
        if any(not damage.get(factory) for factory in factories):
            raise ValueError("Review each selected factory's remaining production damage.")
        for factory in factories:
            latest_damage = max(i for i, entry in enumerate(self.entries) if entry["kind"] == ENGINEERING_EVENT
                                and entry["payload"]["operation"] == "record_factory_hits"
                                and entry["payload"]["factory_ids"] == [factory])
            row = self.entries[latest_damage]["payload"]
            if row["window"][0] == self.window[0] and not any(
                event["kind"] in (FACTORY_SRP_PRODUCTION, SOVIET_AIR_PRODUCTION)
                and event["payload"].get("unit_id") == factory for event in self.entries[latest_damage + 1:]
            ):
                raise ValueError("Production damage must affect at least one owning Initial Phase before repair.")
        payload["factory_work"] = [min(damage[factory], 1 if size == Fraction(1, 2) else 2) for factory in factories]
        after = {**unit, "ground_movement": {"window": self.window, "mode": "Tactical", "spent": str(printed)}}
        return [{"unit_id": uid, "before": unit, "after": after, "mp": str(printed), "rate": str(printed)}]

    def bridge_class(self, end, reviewed):
        view = self.view
        side = self.rail.neighbors(self.site).get(end)
        props = view.map_definitions.get(self.site, {}).get("hexsides", {}).get(str(side), {})
        waterway = props.get("waterway")
        if waterway in ("Minor River", "Canal", "Wadi") and reviewed != "minor":
            raise ValueError("This reviewed crossing is a minor bridge.")
        if waterway == "Major River" and reviewed == "minor":
            raise ValueError("This reviewed crossing requires a major bridge classification.")
        return reviewed

    def demolish_bridge(self, end, contributions):
        view = self.view
        if view.hexes[end].get("owner_side") != self.side:
            raise ValueError("Review friendly ownership of the bridge before demolition.")
        definitions = view.load_unit_definitions_lookup()
        enemy = view.enemy_ground_hexes(self.side, definitions)
        if not enemy & view.hex_distances([self.site, end], 4).keys():
            raise ValueError("Demolition needs a reviewed opposing ground counter within four hexes.")
        selected = [uid for uid, amount in contributions.items() if to_fraction(amount)]
        if len(selected) != 1 or to_fraction(contributions[selected[0]]) != 1:
            raise ValueError("Select one friendly ground counter at either end to spend 1 MP.")
        uid = selected[0]
        unit = view.units.get(uid, {})
        definition = definitions.get(unit.get("type_id"), {})
        quote = classify_ground_unit_movement(definition, active_face=view.effective_unit_face(unit))
        phase = self.window[2]
        if (unit.get("hex_key") not in (self.site, end) or quote["status"] != "allowed" or unit.get("entrained")
                or view.campaign_unit_side(definition) != self.side or view.overrun_movement_ended(unit)
                or opening_movement_restriction(unit, view.turn_state) or quote["value"]["is_rail_only"]):
            raise ValueError("Choose an eligible, unentrained ground counter next to this bridge.")
        if phase == "pursuit_movement":
            from game.movement_sequence import pursuit_ground_issue
            if reason := pursuit_ground_issue(view):
                raise ValueError(reason)
        allowance, mode = view.counter_movement_allowance(unit)
        prior = view.committed_movement(unit) or {}
        if phase == "reaction_movement" and not prior.get("reaction_target"):
            raise ValueError("Confirm the ground counter's eligible Reaction movement before demolition.")
        spent = view.movement_points_spent(unit) + 1
        if mode not in ("Tactical", "Pursuit", "Road Pursuit", "Reaction") or spent > allowance:
            raise ValueError("This counter lacks a movement point in an eligible mode.")
        after = {**unit, "ground_movement": {**prior, "window": self.window, "mode": mode, "spent": str(spent)}}
        return [{"unit_id": uid, "before": unit, "after": after, "mp": 1, "rate": "1"}]

    def rebuild(self, payload, prior, sites, contributions, long_soviet_rebuild):
        view = self.view
        if self.window[2] != "initial_administration" or prior["hits"] != 3:
            raise ValueError("Start or continue a destroyed major bridge rebuild in Initial Administration.")
        if long_soviet_rebuild and (prior["bridge_class"] != "soviet_major" or not set(prior["rail_lines"]) &
                                    {"High Capacity Railway", "Broad Gauge High Cap RR"}):
            raise ValueError("The 40-turn exception requires a reviewed Soviet high-capacity major bridge south of Kiev.")
        duration = 40 if long_soviet_rebuild else 6
        selected = sorted(uid for uid, amount in contributions.items() if to_fraction(amount))
        candidates = self.builders(sites, require_tactical=False)
        if any(uid not in candidates or candidates[uid][1] not in CONSTRUCTION_KINDS for uid in selected):
            raise ValueError("Assign construction-capable engineers at either end of the bridge.")
        size = sum(candidates[uid][2] or 0 for uid in selected)
        if long_soviet_rebuild:
            if (len(selected) != 1 or size != 1 or any(view.ground_supply_status(candidates[uid][0])
                                                       not in ("General", "Offensive") for uid in selected)):
                raise ValueError("The Soviet exception requires one construction-capable regiment in supply.")
        elif size < 2:
            raise ValueError("A major bridge rebuild requires at least 2 SP of construction-capable engineers.")
        elapsed = 0
        if prior["operation"] == "rebuild_bridge":
            if self.window[0] == prior["window"][0]:
                raise ValueError("Review this bridge rebuild once per Game Turn.")
            if (self.window[0] == prior["window"][0] + 1 and selected == prior["engineers"]
                    and duration == prior["duration"]):
                old_index = max(i for i, entry in enumerate(self.entries)
                                if entry["kind"] == ENGINEERING_EVENT and entry["payload"] is prior)
                interrupted = any(change["unit_id"] in selected and (
                    not change["after"] or change["after"].get("hex_key") not in sites)
                    for entry in self.entries[old_index + 1:] for change in counter_changes(entry))
                if not interrupted:
                    elapsed = prior["elapsed"] + 1
        payload.update(engineers=selected, elapsed=elapsed, duration=duration)
        return 0 if elapsed == duration else 3

    def air_works(self, operation, payload, props, mud, axis_restricted, end):
        view, site = self.view, self.site
        previous = AirbaseOperations(view, site).initial()
        active = previous if previous and not previous.get("removed") else None
        town = (props.get("settlement") or {}).get("type")
        if town == "Great City" or props.get("surface") not in ("Land", "Mixed land/water"):
            raise ValueError("Select an eligible hex outside Great Cities. Frozen strips require reviewed partial water.")
        work_site = site
        if operation == "build_airstrip" and end is not None:
            ice = sea_ice_conditions(view).get(site)
            weather = view.evaluate_hex_weather(site).get("value") or {}
            if (props.get("surface") != "Mixed land/water" or end not in self.rail.neighbors(site)
                    or view.hexes.get(end, {}).get("owner_side") != self.side
                    or view.map_definitions.get(end, {}).get("surface") not in ("Land", "Mixed land/water")
                    or ice != "coastal" and not ("Lakes" in (props.get("terrain") or ()) and weather.get("frozen_tier", 0))):
                raise ValueError("A frozen strip needs reviewed partial frozen water and a friendly adjacent coastal working hex.")
            work_site = end
            payload["end"] = list(end)
        if active and active["side"] != self.side:
            raise ValueError("Review the airbase's change of ownership first.")
        built = [row for row in engineering_records(self.entries) if tuple(row["site"]) == site]
        if operation == "build_airfield":
            if mud is not False:
                raise ValueError("Airfields cannot be built in mud.")
            if not town or town in ("None", "Absent", "Unknown"):
                if set(props.get("terrain") or ()) & {"Mountain", "Mountains", "Swamp", "Salt Marsh", "Sandy Desert"}:
                    raise ValueError("This terrain needs a city or town to support an airfield.")
            imported = sum(bool(unit.get("airfield")) and unit["hex_key"] == site for unit in view.units.values())
            count = 0 if active is None else active.get("constructed_fields", sum(row["operation"] == "build_airfield" for row in built))
            if (imported if active else 0) + count >= 4:
                raise ValueError("A hex can contain at most four constructed airfields.")
            if self.side == "axis":
                if type(axis_restricted) is not bool:
                    raise ValueError("Review the Axis airbase-engineer geographic restriction.")
                if axis_restricted and not any(kind == "Airbase Engineer" for _, kind, _, _ in self.builders([site]).values()):
                    raise ValueError("This Axis site requires an Airbase Engineer in addition to the builders.")
            capacity, base = 3, 3
        else:
            if (active and (active.get("strip") or active["capacity"] > active["hits"])
                    or active is None and town in ("Large Town", "Small City", "Major City")):
                raise ValueError("An operational airfield/airport or recorded airstrip already occupies this hex.")
            capacity, base = 1, 2
        descriptor = self.base_descriptor()
        intrinsic = 0
        if previous is None and operation == "build_airfield":
            intrinsic = {"Major City": 6, "Small City": 3, "Large Town": 1}.get(town, 0)
        payload.update(before_base=previous, starting_airport_capacity=intrinsic)
        payload["after_base"] = {**(active or {}), "side": self.side, "base": (active or {}).get("base", descriptor),
                                 "capacity": (active or {}).get("capacity", 0) + capacity + intrinsic,
                                 "hits": (active or {}).get("hits", 0)}
        payload["after_base"].pop("water_only", None)
        payload["after_base"].pop("water_tender", None)
        if operation == "build_airstrip":
            payload["after_base"].update(strip=True, strip_station=list(work_site))
        else:
            payload["after_base"].update(field_capacity=(active or {}).get("field_capacity", 0) + 3,
                                         constructed_fields=count + 1)
            if "mud_field_sizes" in (active or {}):
                payload["after_base"]["mud_field_sizes"] = [*active["mud_field_sizes"], 3]
            if (active or {}).get("strip"):
                payload["after_base"]["capacity"] -= 1
                payload["after_base"].pop("strip")
                payload["after_base"].pop("strip_station", None)
        if operation == "build_airfield" and axis_restricted:
            payload["after_base"]["restricted_capacity"] = (previous or {}).get("restricted_capacity", 0) + 3
        payload["axis_restricted"] = axis_restricted
        return base, work_site

    def base_descriptor(self):
        key = self.site
        label = self.view.mapped_hex_reference(key)
        return {"kind": "airbase", "hex_key": list(key), "id": on_map_location_id("airbase", key),
                "name": label, "reference": label, "source": {
                    "file": "Campaign engineering review", "edition": "R16a", "printed_page": 99, "pdf_page": 101}}

    def labour_rate(self, unit, kind, size, rate, labour, construction):
        if not labour:
            return rate, None
        if labour not in ("civilian", "slave") or kind != "Construction Engineer" or labour == "slave" and not construction:
            raise ValueError("Labour assistance requires a qualifying Construction Engineer and operation.")
        view = self.view
        site = unit["hex_key"]
        definition = view.load_unit_definitions_lookup()[unit["type_id"]]
        nation = nationality_key(definition.get("nationality") or "")
        for city in (site, *self.rail.neighbors(site)):
            props = view.map_definitions.get(city, {})
            name = (props.get("settlement") or {}).get("type")
            homeland = nationality_key(view.starting_nationality(city) or "")
            if (not terrain_component_verified(props) or not homeland or name not in ("Great City", "Major City", "Small City")
                    or view.hexes.get(city, {}).get("owner_side") != self.side):
                continue
            if labour == "civilian" and homeland == nation and (name != "Small City" or size <= 1):
                return max(1, floor(rate / 2)), city if name == "Small City" else None
            if (labour == "slave" and name == "Major City" and homeland != nation
                    and nation in ("germany", "soviet union", "ussr")
                    and any(ownership_change.get("key") in (city, list(city))
                            and ownership_change["before"] == ("allied" if self.side == "axis" else "axis")
                            and ownership_change["after"] == self.side
                            for entry in self.entries for ownership_change in ownership_changes(entry))):
                return max(1, floor(rate / 2)), None
        raise ValueError("The selected unit needs a verified eligible city and national or capture evidence for labour.")

    def fund(self, contributions, sites, eligible, base, weather, mud, *, construction, mud_exempt, flood, freezing,
             fixed_rate, bai_level, projects, labour, glider_engineers):
        builders = self.builders(sites, glider_engineers=glider_engineers)
        changes, progress = [], Fraction(0)
        small_city_use = {}
        for uid, mp in contributions.items():
            amount = to_fraction(mp)
            if not amount:
                continue
            if uid not in builders:
                raise ValueError("Select an eligible engineer in a working hex.")
            unit, kind, size, available = builders[uid]
            if kind not in eligible or not 1 <= amount <= available:
                raise ValueError(f"{unit['name']} cannot contribute {amount} Tactical MPs to this job.")
            if construction and self.view.ground_supply_status(unit) not in ("General", "Offensive", "E1"):
                raise ValueError(f"Review {unit['name']}'s supply before assigning new construction.")
            rate = (to_fraction(fixed_rate) if fixed_rate is not None else
                    work_rate(base, size, weather, mud, mud_exempt=mud_exempt, flood=flood, freezing=freezing))
            rate, small_city = self.labour_rate(unit, kind, size, rate, labour, construction)
            if small_city is not None:
                total = small_city_use.get(small_city, 0) + size
                if total > 1:
                    raise ValueError("A small city can support at most 1 SP of construction engineers.")
                small_city_use[small_city] = total
            rate += engineering_bai_cost(bai_level)
            spent = self.view.movement_points_spent(unit) + amount
            after = {**unit, "ground_movement": {"window": self.window, "mode": "Tactical", "spent": str(spent)}}
            changes.append({"unit_id": uid, "before": unit, "after": after, "mp": str(amount), "rate": str(rate)})
            progress += amount / rate
        if progress != projects:
            raise ValueError(f"These contributions fund {progress}. Fund exactly {projects} complete project(s).")
        return changes
