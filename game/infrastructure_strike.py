"""Fly a reviewed operational strike against a port or rail line."""
from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.airbase_strike import AirbaseStrike
from game.air_weather import ground_bombing_weather
from game.interdiction import sea_bai_target
from game.movement_sequence import require_naval_side, sortie
from game.naval_routes import naval_route_state
from game.rail_work import RailNetwork, RailWork
from game.target_aa import bai_area, multi_hex_fire
from maps.mapping_fields import terrain_component_verified
from maps.sea_geometry import reviewed_sea_zone
from rules.airbase_strike import strike_factors
from rules.air_operations import aircraft_wing_size, unbracketed_code_t
from rules.air_weather import reviewed_ground_bombing_scale, reviewed_sea_bombing_scale, sea_bombing_points
from rules.close_air_support import JU88C6_CONFIGURABLE_T
from rules.engineering import (IMMEDIATE_BRIDGE_OPERATIONS, bridge_bombing_damage, facility_bombing_hits,
                               facility_hit_count, naval_facility_works)
from rules.foundations import to_fraction
from rules.initial_phase import naval_air_codes
from rules.interdiction import BAI_KINDS, bai_ceiling, bai_delivery
from rules.infrastructure_strike import (
    INFRASTRUCTURE_PHASES, INFRASTRUCTURE_TARGETS, RIVER_BOMBING_WATERS, infrastructure_hits, port_hit_total, port_hits,
)
from rules.movement_sequence import NAVAL_ORDER_WINDOWS
from rules.naval_service import facility_repair_bookings, repair_ship_bombing_result, repair_ship_group_losses
from rules.opening_setup import PORT_BASING_CAPACITY
from rules.rail_capacity import CapacityLedger
from rules.rail_marshalling import YARD_CITY_LIMITS, is_yard_work, yard_impact
from rules.terminal_supply import river_qm_damage, river_qm_faces, river_qm_hull_capacity


class InfrastructureStrike(AirbaseStrike):
    opening_airbase_attack = False
    def __init__(self, view, kind):
        super().__init__(view)
        self.kind = kind
        self.ground_attack_configured = set()

    def available(self):
        view = self.view
        return bool(view.board_records) and not view.history_blocked() and view.movement_window()[2] in INFRASTRUCTURE_PHASES[self.kind]

    def target_type(self, site, side):
        view = self.view
        if self.kind == "bai":
            if site not in view.hexes or view.map_definitions.get(site, {}).get("surface") not in ("Land", "Mixed land/water"):
                raise ValueError("Choose a mapped land hex as the centre of the land interdiction mission.")
            return None
        if self.kind == "sea_bai":
            return sea_bai_target(view, site)
        if self.kind == "bridge":
            return self.bridge_targets(site, side)
        if self.kind == "river_craft":
            from game.river_operations import RiverOperations

            river = RiverOperations(view)
            targets = {}
            for uid, unit in view.units.items():
                if unit["hex_key"] != site:
                    continue
                try:
                    info = river.unit_info(uid)
                except ValueError:
                    definition = river.definitions.get(unit["type_id"], {})
                    if not river_qm_faces(definition) or unit.get("entrained") or unit.get("naval_cargo"):
                        continue
                    capacity = river_qm_hull_capacity(definition["ground"])
                    owner = view.campaign_unit_side(definition)
                    if (not capacity or owner not in ("axis", "allied")
                            or not (river.routes.port(site) or any(river.routes.river_sides(site, True)))):
                        continue
                    info = unit, site, owner, "RQM", capacity
                if info[2] != side:
                    targets[uid] = info
            if not targets:
                raise ValueError("Choose a hex with a verified opposing river craft or River Quartermaster.")
            return targets
        if self.kind == "coastal_battery":
            from game.fortification_operations import FortificationOperations

            forts = FortificationOperations(view, site)
            targets = {uid: unit for uid, (unit, definition, _) in forts.batteries().items()
                       if view.campaign_unit_side(definition, unit) == ("allied" if side == "axis" else "axis")}
            if not targets:
                raise ValueError("Choose a hex with a reviewed opposing coastal battery.")
            return targets
        owner = view.hexes.get(site, {}).get("owner_side")
        if owner not in ("axis", "allied") or owner == side:
            raise ValueError("Review the opposing ownership of the selected target hex.")
        if self.kind == "port":
            props = view.map_definitions.get(site, {})
            name = (props.get("port") or {}).get("type")
            if name not in PORT_BASING_CAPACITY or not props.get("port_component_verification_source"):
                raise ValueError("Choose a port verified against the printed map.")
            return name
        if self.kind == "naval_facility":
            history = view.action_history
            targets = {name: state for (key, name), state in naval_facility_works(history["entries"][:history["cursor"]]).items()
                       if key == site and any(state["printed"])}
            if not targets:
                raise ValueError("Review the separate opposing naval facility and its printed capacity in Engineering Projects.")
            return targets
        network = RailNetwork(view)
        reviewed_links = [(neighbor, kind) for neighbor, kind in network.links.get(site, ()) if network.reviewed(site, neighbor)]
        if not reviewed_links:
            raise ValueError("Choose a hex on a verified printed rail link.")
        if self.kind == "yard":
            props = view.map_definitions.get(site, {})
            city = (props.get("settlement") or {}).get("type")
            if city not in YARD_CITY_LIMITS or (props.get("review_status") != "Verified"
                                               and props.get("details_review_status") != "Verified"):
                raise ValueError("Choose a rail marshalling yard at a verified Small, Major, or Great City.")
            if network.state.hex_break(site):
                raise ValueError("A yard with a recorded rail break still needs a functioning rail supply line.")
            return city
        return None

    def bridge_targets(self, site, side):
        view = self.view
        network = RailNetwork(view)
        targets = {}
        for end in network.neighbors(site):
            bridge = network.state.bridge_works.get(frozenset((site, end)))
            owners = {view.hexes.get(key, {}).get("owner_side") for key in (site, end)}
            if (not bridge or not network.reviewed(site, end) or not (owners & ({"axis", "allied"} - {side}))
                    or bridge["operation"] not in IMMEDIATE_BRIDGE_OPERATIONS and not network.state.ready(bridge)
                    or network.state.bridge_condition(bridge) in ("destroyed", "soviet_major")):
                continue
            targets[end] = bridge
        if not targets:
            raise ValueError("Select a reviewed bridge with an opposing bank and no pending bridge work.")
        return targets

    def river_water(self, site):
        props = self.view.map_definitions.get(site, {})
        if terrain_component_verified(props):
            if props.get("surface") == "Land":
                return "Inland river"
            if props.get("surface") == "Water" and props.get("water_body") == "Inland Lake":
                return "Full Lake"
        anchors, _ = naval_route_state(self.view)
        if site in anchors or reviewed_sea_zone(site, props):
            return "Coastal sea zone"
        return None

    def yard_network(self, target):
        view = self.view
        side = view.hexes[target]["owner_side"]
        rail = RailNetwork(view)
        ledger = CapacityLedger(rail.entries)
        work = RailWork(view)
        networks = {key for neighbor, kind in rail.links.get(target, ()) if rail.reviewed(target, neighbor)
                    and not (use := rail.use(target, neighbor, kind)).supply
                    and (key := work.network_at(ledger, target, use.gauge, side)) is not None}
        if len(networks) != 1:
            raise ValueError("Resolve the yard's rail network in the network review before bombing.")
        network = networks.pop()
        if ledger.limit(view.movement_window()[0], network) is None:
            raise ValueError("Review the yard network's military rail capacity before bombing.")
        return network

    def operational(self, unit, definition, ratings):
        return to_fraction(ratings.get("close_air_support"))

    def bai_bonus(self, unit, definition, face):
        rating = definition["aircraft"][face]
        if "T" not in (rating.get("capacity_code") or "").upper():
            return 0
        if unit["type_id"] == JU88C6_CONFIGURABLE_T and unit["unit_id"] not in self.ground_attack_configured:
            return 0
        size = aircraft_wing_size(definition, face)
        if size not in (1, to_fraction("1/2")):
            raise ValueError("Review the size of the Code T interceptor or bomber before an interdiction sortie.")
        return 5 if size == 1 else 2

    def bombing_ceiling(self, printed, distance, reach, extended, *, unit, definition, face):
        if self.kind not in BAI_KINDS:
            return super().bombing_ceiling(printed, distance, reach, extended, unit=unit, definition=definition, face=face)
        dive = (definition["aircraft"][face].get("aircraft_type_code") or "").strip().upper() == "D"
        return bai_ceiling(printed, distance, reach, extended, dive, self.bai_bonus(unit, definition, face))

    def rating(self, uid, target):
        naval_window = self.view.movement_window()[2] in NAVAL_ORDER_WINDOWS
        naval_target = self.kind in ("port", "naval_facility")
        unit, side, definition, face = self.ready_aircraft(
            uid, naval=naval_window and (naval_target or self.kind == "sea_bai"), target=None if naval_window else target)
        if self.kind != "sea_bai":
            self.target_type(target, side)
        ratings = definition["aircraft"][face]
        code = (ratings.get("capacity_code") or "").strip().upper()
        if naval_target and code in ("", "UNKNOWN"):
            raise ValueError("Review the aircraft's naval cooperation codes.")
        naval_codes = "SVMA" if self.kind == "naval_facility" else "SVMAO"
        naval = naval_target and any(letter in code for letter in naval_codes) and code != "N/A"
        if (naval and not naval_window or naval_window and not (naval_target or self.kind == "sea_bai")
                or naval_window and self.kind == "naval_facility" and not naval):
            raise ValueError("Use a naval segment for naval cooperation attacks and the ground/air substep for other bombing.")
        if self.kind == "sea_bai":
            require_naval_side(self.view, side, cooperation=True)
            if not naval_air_codes(ratings):
                raise ValueError("Sea-zone interdiction requires a naval-coded aircraft.")
        load = self.bombing_load(unit, target, definition, face)
        if self.kind == "bridge" and not load["dive"] and unbracketed_code_t(code):
            load["target_code_t"] = True
        if self.kind in BAI_KINDS:
            load["bai_bonus"] = self.bai_bonus(unit, definition, face)
            if unit["type_id"] == JU88C6_CONFIGURABLE_T:
                load["bai_ground_configuration"] = uid in self.ground_attack_configured
        if self.kind == "sea_bai":
            if bai_ceiling(to_fraction(load["printed"]), load["distance"], to_fraction(load["range"]),
                           load["extended"], load["dive"], 0) <= 0:
                raise ValueError("Sea-zone interdiction requires operational bombing factors within range.")
            load["naval_codes"] = "".join(sorted(naval_air_codes(ratings)))
        return unit, side, load

    def sea_aa(self, target, side, area, count, *, night=False, extra_drm=0):
        if type(count) is not int or count < len(area):
            raise ValueError(f"Review the total printed sea-zone hex count (at least {len(area)} mapped members).")
        return multi_hex_fire(self.view, target, side, area, count, "sea_bai", night=night, extra_drm=extra_drm)

    def bridge_aa(self, target, end, side, *, night=False, determined=False, extra_drm=0):
        banks = (target, end)
        return {**multi_hex_fire(self.view, target, side, banks, 1, "bridge", night=night, determined=determined,
                                 extra_drm=extra_drm), "banks": [list(key) for key in banks]}

    def mission_weather(self, target, side, *, zone=None):
        if self.kind != "sea_bai":
            return ground_bombing_weather(self.view, target, side)
        from game.air_weather import sea_bombing_support
        from game.naval_routes import naval_weather

        sea = naval_weather(self.view, target, zone=zone).get("sea_condition")
        if sea is None:
            return None
        review = {"sea": sea, "nearby": sea_bombing_support(self.view, zone, side)}
        return {**review, "scale": str(sea_bombing_points(1, sea, review["nearby"]))}

    def record(self, target, side, committed, *, ruling, defense=None, defense_faces=None, hit_faces=None,
               functioning_yard=False, bridge_end=None, unit_target=None, river_water=None, facility_clear=False):
        view = self.view
        if not self.available() or not committed or not ruling.strip():
            raise ValueError("Select ready aircraft and record the operating conditions during the bombing window.")
        require_naval_side(view, side, cooperation=True)
        order = sortie(view, side, f"infrastructure_strike:{self.kind}", committed, target)
        if view.movement_window()[2] not in NAVAL_ORDER_WINDOWS:
            from game.movement_sequence import orders

            plan = (defense or {}).get("formation") or {}
            region = plan.get("night_region") if plan.get("night") else None
            mission = orders(view).missions[order["movement_mission"]] if order else {}
            if issue := self.winter_order_issue(target, mission.get("night_region") if order else region):
                raise ValueError(issue)
            if mission.get("night_region") and region != mission["night_region"]:
                raise ValueError("Resolve bombing using the night region in the sealed order.")
        target_type = self.target_type(target, side)
        bridge = None
        if self.kind == "bridge":
            bridge = target_type.get(bridge_end)
            if bridge is None:
                raise ValueError("Choose the bridge at a specific adjacent hexside.")
        if self.kind == "river_craft":
            mapped_water = self.river_water(target)
            if (unit_target not in target_type or river_water not in RIVER_BOMBING_WATERS
                    or mapped_water and mapped_water != river_water):
                raise ValueError("Choose the opposing craft and confirm the mapped or reviewed type of water.")
        if self.kind == "coastal_battery" and unit_target not in target_type:
            raise ValueError("Choose the specific opposing coastal battery.")
        if self.kind == "naval_facility" and unit_target not in target_type:
            raise ValueError("Choose the specific opposing naval facility.")
        zone, area, link, aa_evidence = None, (), (), None
        if self.kind == "sea_bai":
            zone, area, link = target_type
            defense = defense or {}
            if defense.get("determined"):
                raise ValueError("Use ordinary area AA against sea-zone interdiction.")
            if defense.get("calculate_aa"):
                aa_evidence = self.sea_aa(target, side, area, defense.get("bai_hex_count"),
                                          night=bool((defense.get("formation") or {}).get("night")),
                                          extra_drm=defense.get("aa_drm", 0))
        if bridge is not None and defense and defense.get("calculate_aa") is True:
            aa_evidence = self.bridge_aa(target, bridge_end, side, night=bool((defense.get("formation") or {}).get("night")),
                                         determined=defense.get("determined", False), extra_drm=defense.get("aa_drm", 0))
        yard_network = None
        if self.kind == "yard":
            if functioning_yard is not True:
                raise ValueError("Confirm the yard has a functioning rail supply line from an enemy source or terminal.")
            yard_network = self.yard_network(target)
        loads, defended, changes, _ = self.resolve_flight(target, side, committed, defense, defense_faces,
                                                          mission_kind="infrastructure_bombing",
                                                          defense_label={"port": "Port bombing", "naval_facility": "Port bombing",
                                                                         "bai": "BAI", "sea_bai": "Sea-zone BAI"}.get(self.kind),
                                                          aa_evidence=aa_evidence)
        roll = None
        weather = self.mission_weather(target, side, zone=zone)
        scale = (reviewed_sea_bombing_scale(weather) if self.kind == "sea_bai"
                 else reviewed_ground_bombing_scale(weather))
        if self.kind in BAI_KINDS:
            points, hits = bai_delivery(loads, weather_scale=scale)
        else:
            points = strike_factors(loads, weather_scale=scale)
            if self.kind == "river_craft":
                points *= RIVER_BOMBING_WATERS[river_water]
            threshold = INFRASTRUCTURE_TARGETS[self.kind]
            if 0 < points < threshold:
                roll = view.dice_service.roll("percentile", purpose=f"{self.kind.title()} bombing fractional hit",
                                              manual_faces=hit_faces)
            hits = infrastructure_hits(self.kind, points, roll["value"] if roll else None)
        before_hits = after_hits = None
        history = view.action_history
        entries = history["entries"][:history["cursor"]]
        if self.kind == "port":
            before_hits = port_hits(entries, target, view.movement_window()[0])
            after_hits = port_hit_total(PORT_BASING_CAPACITY[target_type], before_hits, hits)
        river_strike = None
        if self.kind == "river_craft":
            from game.river_operations import RiverOperations

            craft, _, target_side, code, printed = target_type[unit_target]
            hull_changes = {}
            effect = None
            if hits:
                if code == "RQM":
                    hull_changes[unit_target] = river_qm_damage(craft, printed, hits)
                else:
                    effect = RiverOperations(view).hull_effect(unit_target, code, printed, hits, hull_changes, from_air=True)
            changes.update({uid: {"unit_id": uid, "before": view.units[uid], "after": after}
                            for uid, after in hull_changes.items()})
            river_strike = {"unit_id": craft["unit_id"], "side": target_side, "water": river_water, "effect": effect}
            if code == "RQM":
                river_strike["rqm_capacity"] = str(printed)
        row = {"site": list(target), "window": view.movement_window(), "side": side, "target_kind": self.kind,
               "port_type": target_type if self.kind == "port" else None, "before_hits": before_hits, "after_hits": after_hits,
               "loads": loads, "defense": defended, "points": str(points), "roll": roll, "hits": hits,
               "weather_adjustment": weather,
               "ruling": ruling.strip(), **order}
        if self.kind == "yard":
            applied, rail_break = yard_impact(
                [entry["payload"] for entry in entries if is_yard_work(entry)], target,
                row["window"], target_type, hits,
            )
            row.update(yard_city=target_type, yard_network=yard_network, yard_hits=applied,
                       yard_break=rail_break, functioning_yard=True)
        if bridge is not None:
            damage = bridge_bombing_damage(bridge["bridge_class"], bridge["hits"], bridge["connected"], hits)
            row["bridge_strike"] = {"site": list(target), "end": list(bridge_end), "bridge_class": bridge["bridge_class"],
                                    "rail_lines": bridge["rail_lines"], "prior_hits": bridge["hits"],
                                    "prior_connected": bridge["connected"], **damage}
        if river_strike is not None:
            row["river_strike"] = river_strike
        if self.kind == "coastal_battery":
            row["battery_strike"] = {"unit_id": unit_target, "side": "allied" if side == "axis" else "axis"}
        if self.kind == "naval_facility":
            state = target_type[unit_target]
            prior = facility_hit_count(state, row["window"][0])
            applied = facility_bombing_hits(state["printed"], prior, hits)
            row["facility_strike"] = {"facility": unit_target, "capacity": state["printed"], "prior_hits": prior,
                                      "applied_hits": applied, "clear": facility_clear is True}
            if applied >= 2:
                from game.naval_task_groups import NavalTaskGroups

                if facility_clear is not True:
                    raise ValueError("Confirm no shipping is missing from the recorded construction and repair roster.")
                groups = NavalTaskGroups(view)
                states, engagements = groups.states(), groups.engagements()
                checks, affected_groups = {}, {}
                for uid, booking in facility_repair_bookings(entries, target, unit_target).items():
                    before = view.units.get(uid)
                    profile = booking["payload"]
                    if (not before or before["hex_key"] != target or profile["side"] == side
                            or profile["operation"] != (before.get("naval_port_work") or {}).get("kind")
                            or any(ship.get("naval_air_home") == uid or ship.get("deck_partner") == uid
                                   for ship in view.units.values())):
                        raise ValueError("Resolve unsupported construction or repair ships at this facility before bombing.")
                    group = before.get("naval_task_group")
                    if group and (group not in states or group in engagements or not states[group]["port"]
                                  or groups.group_side(group) != profile["side"] or states[group].get("cargo")
                                  or states[group].get("refueling") or uid not in states[group]["members"]):
                        raise ValueError("Review the ship's docked task group and resolve any cargo or refueling first.")
                    after, rolls = before, []
                    for _ in range(applied // 2):
                        die = view.dice_service.roll("percentile", purpose=f"Repair ship bombing · {before['name']}")
                        rolls.append(die)
                        after = repair_ship_bombing_result(after, profile["ship_code"], profile["protection"], [die], 1)
                        if after is None:
                            if group:
                                affected_groups[group] = states[group]
                            break
                    checks[uid] = {"booking": booking["action_id"], "code": profile["ship_code"],
                                   "protection": profile["protection"], "rolls": rolls}
                    changes[uid] = {"unit_id": uid, "before": before, "after": after}
                row["facility_strike"]["ship_checks"] = checks
                if affected_groups:
                    row["facility_strike"]["before_groups"] = affected_groups
                    row["facility_strike"]["after_groups"] = repair_ship_group_losses(
                        affected_groups, [changes[uid] for uid in checks], target)
        if self.kind in BAI_KINDS:
            row.update(bai_area=[list(site) for site in (area or bai_area(view, target))], bai_level=hits)
        if zone:
            row.update(sea_zone=zone, ferry_link=[list(site) for site in link])
        snapshots = list(changes.values())
        pictures = {item["unit_id"]: face_pixmap(item["after"], view.counter_project_dir)
                    for item in snapshots if item["after"] and item["after"]["hex_key"] is not None}
        row["counter_changes"] = snapshots
        result = (f"{zone + ' · ' if zone else ''}BAI level {hits}" if self.kind in BAI_KINDS
                  else f"{self.kind} bombing · {row.get('yard_hits', hits)} hits")
        append_event(view.action_history, "infrastructure_strike", row, f"{view.mapped_hex_reference(target)} · {result}")
        view.apply_combat_counter_snapshots(snapshots, "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
