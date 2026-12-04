"""Prepare fire support in the naval segment and apply it to the later ground battle."""
from collections import defaultdict

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.naval_routes import naval_weather
from game.naval_spotting import NavalSpotting
from game.naval_task_groups import NavalTaskGroups
from game.coastal_supply import coastal_profile
from game.soviet_naval_maintenance import SovietNavalMaintenance
from maps.mapping_fields import terrain_component_verified
from rules.engineering import naval_facility_works
from rules.naval_gunfire import (allocate_bombardment, bombard_ship, bombardment_base_route, bombardment_hits, bombardment_survivors,
                                recorded_bombardments, return_port_fire, ship_bombardment_strength, support_factors,
                                support_position, support_strength)
from rules.foundations import to_fraction
from rules.naval_combat import HIT_POINTS, SEA_EFFECTS_DRM, SURFACE_SHIPS, damage_adjusted_gunnery
from rules.naval_service import CAPITAL_SHIPS, MAGAZINE_CHARGES, MAJOR_COMBATANTS, transit_counter_result
from rules.opening_setup import PORT_BASING_CAPACITY


def recorded_naval_support(view, site, side):
    history = view.action_history
    entries = history["entries"][:history["cursor"]]
    fired = {entry["payload"]["mission_id"] for entry in entries if entry["kind"] == "coastal_fire"}
    rows = []
    for entry in entries:
        row = entry.get("payload", {})
        if (entry["kind"] != "naval_gunfire" or recorded_bombardments(row)
                or row["side"] != side or tuple(row["site"]) != site
                or row["window"][:2] != view.movement_window()[:2]):
            continue
        if entry["action_id"] in fired or all(
            (unit := view.units.get(snapshot["unit_id"])) and unit.get("naval_ngs_spent")
            and unit["hex_key"] == tuple(row["before_group"]["site"]) for snapshot in row["counter_changes"]
        ):
            rows.append(row)
    return rows


class NavalGunfire:
    def __init__(self, view):
        self.view = view
        self.groups = NavalTaskGroups(view)

    def coastal_targets(self, group):
        view = self.view
        side = self.groups.group_side(group)
        definitions = view.load_unit_definitions_lookup()
        return {uid: unit for uid, unit in view.units.items()
                if (definition := definitions.get(unit["type_id"], {}))
                and view.campaign_unit_side(definition, unit) in ("axis", "allied")
                and view.campaign_unit_side(definition, unit) != side and coastal_profile(view, unit, definition)}

    def facility_targets(self, group):
        view = self.view
        side = self.groups.group_side(group)
        history = view.action_history
        works = naval_facility_works(history["entries"][:history["cursor"]])
        return sorted((site, facility) for (site, facility), record in works.items()
                      if any(record["printed"]) and view.hexes.get(site, {}).get("owner_side") in ("axis", "allied")
                      and view.hexes[site]["owner_side"] != side)

    def port_ship_targets(self, group):
        view = self.view
        side = self.groups.group_side(group)
        states = self.groups.states()
        busy = self.groups.engagements()
        definitions = view.load_unit_definitions_lookup()
        sides = ("axis", "allied")
        result = {}
        for uid, unit in view.units.items():
            site = unit["hex_key"]
            gid = unit.get("naval_task_group")
            definition = definitions.get(unit["type_id"], {})
            props = view.map_definitions.get(site, {})
            owner = view.hexes.get(site, {}).get("owner_side")
            allegiance = view.campaign_unit_side(definition, unit)
            if (allegiance in sides and allegiance != side and owner == allegiance and site is not None
                    and props.get("port_component_verification_source")
                    and (props.get("port") or {}).get("type") in PORT_BASING_CAPACITY
                    and (gid is None or gid not in busy and states.get(gid, {}).get("port"))
                    and definition.get("counter_category") == "Naval unit" and definition.get("review_status") == "Verified"
                    and "flotilla" not in (definition.get("unit_type") or "").casefold()):
                result[uid] = unit
        return result

    def hull_profile(self, unit):
        definition = self.view.load_unit_definitions_lookup().get(unit["type_id"], {})
        rating = definition.get("naval", {}).get(self.view.effective_unit_face(unit), {})
        code = (rating.get("ship_type") or "").upper()
        protection = to_fraction(rating.get("protection"))
        if (definition.get("review_status") != "Verified" or code not in SURFACE_SHIPS | CAPITAL_SHIPS | MAJOR_COMBATANTS
                or protection.denominator != 1 or not 1 <= protection <= len(HIT_POINTS)):
            raise ValueError("Choose an individually rated naval hull with a reviewed protection rating.")
        return {"code": code, "protection": int(protection)}

    def check_bombardment_target(self, group, fleet, side, site, target, battery_id, facility=None, ship_id=None):
        from game.naval_routes import naval_route_state

        view = self.view
        props = view.map_definitions.get(site, {})
        owner = view.hexes.get(site, {}).get("owner_side")
        if (not terrain_component_verified(props) or props.get("surface") != "Mixed land/water"
                or owner not in ("axis", "allied") or owner == side):
            raise ValueError("Choose a verified opposing coastal bombardment target.")
        if target == "rail":
            from game.rail_work import RailNetwork

            rail = RailNetwork(view)
            if not any(rail.reviewed(site, end) for end, _ in rail.links.get(site, ())):
                raise ValueError("Choose a hex on a verified printed rail link.")
            if rail.state.hex_break(site):
                raise ValueError("This coastal railway already has a recorded break.")
        elif target in ("port", "ship_in_port"):
            if (not props.get("port_component_verification_source")
                    or (props.get("port") or {}).get("type") not in PORT_BASING_CAPACITY):
                raise ValueError("Choose a port verified against the printed map.")
            if target == "ship_in_port" and self.port_ship_targets(group).get(ship_id, {}).get("hex_key") != site:
                raise ValueError("Select an opposing naval counter currently in this port.")
        elif target == "coastal_battery":
            unit = self.coastal_targets(group).get(battery_id)
            if not unit or unit["hex_key"] != site:
                raise ValueError("Select a verified opposing coastal battery in its coastal hex.")
        elif target == "naval_facility":
            if (site, facility) not in self.facility_targets(group):
                raise ValueError("Review the opposing naval facility and its separate repair and build capacity.")
        elif target == "airbase":
            from game.airbases import recorded_airbase

            base = recorded_airbase(view, site)
            if not base or base["side"] != owner or base.get("removed") or base.get("water_only"):
                raise ValueError("Choose a registered opposing airbase in this coastal hex.")
        else:
            raise ValueError("Choose a supported bombardment target.")
        anchors, _ = naval_route_state(view)
        if target == "ship_in_port" and site not in anchors:
            raise ValueError("Review the target port's sea zone before bombarding its ships.")
        if site in anchors and anchors[site] != fleet["zone"].upper():
            raise ValueError("Move into the reviewed sea zone adjacent to the bombardment target.")

    def record(self, group, site, ship_ids, *, gunnery, spotted_gunnery=0, ruling, bombardment=None, battery_id=None,
               allocations=None, facility=None, ground_faces=None, port_fire=None, ship_id=None, naval_faces=None, sea=None):
        view, window = self.view, self.groups.require_window()
        before = self.groups.states().get(group)
        if (not before or group in self.groups.engagements() or not ruling.strip()
                or not ship_ids or len(ship_ids) != len(set(ship_ids)) or not set(ship_ids) <= set(before["members"])):
            raise ValueError("Choose available ships and a firing position, and review the adjacent sea zone and response to fire.")
        side = self.groups.group_side(group)
        self.groups.check_side_order(side, window)
        maintenance = SovietNavalMaintenance(view)
        maintenance.require_assigned(set(ship_ids))
        maintenance.ledger.activity(ship_ids, window[0], True)
        weather = naval_weather(view, tuple(before["site"]), zone=before["zone"]).get("sea_condition")
        if weather is None and sea is None and isinstance(port_fire, dict):
            reviewed = {order.get("sea") for order in port_fire.values() if isinstance(order, dict) and order.get("sea")}
            if len(reviewed) > 1:
                raise ValueError("Use the same sea condition for each target in this firing position.")
            sea = next(iter(reviewed), None)
        sea = weather or sea
        if sea not in SEA_EFFECTS_DRM:
            raise ValueError("Review the sea condition at the firing position.")
        strength = support_strength(gunnery, spotted_gunnery, sea)
        _, adjusted_spotted = support_factors(gunnery, spotted_gunnery, sea)
        if allocations is None and bombardment in ("naval_facility", "airbase", "ship_in_port"):
            points = support_strength(gunnery, 0, sea) if bombardment == "ship_in_port" else strength
            allocations = [{"target": bombardment, "site": site, "points": str(points),
                            **({"facility": facility} if facility is not None else {}),
                            **({"ship_id": ship_id} if ship_id is not None else {})}]
            bombardment, facility, ship_id = None, None, None
        is_bombardment = allocations is not None or bombardment is not None
        after = support_position(before, window, bombardment=is_bombardment)
        if allocations is not None:
            if any(value is not None for value in (bombardment, battery_id, facility, ship_id)):
                raise ValueError("Use the allocated targets for this bombardment.")
            allocations = allocate_bombardment(allocations, strength, site_key=view.canonical_hex_key,
                                               spotted_gunnery=adjusted_spotted)
            site = tuple(allocations[0]["site"])
            for attack in allocations:
                self.check_bombardment_target(group, before, side, tuple(attack["site"]), attack["target"],
                                               attack.get("battery_id"), attack.get("facility"), attack.get("ship_id"))
        elif bombardment is not None:
            self.check_bombardment_target(group, before, side, site, bombardment, battery_id)
        else:
            props = view.map_definitions.get(site, {})
            if not terrain_component_verified(props) or props.get("surface") not in ("Mixed land/water", "Land"):
                raise ValueError("Choose a verified coastal or first inland battle hex.")
            if props["surface"] == "Land" and not any(
                    terrain_component_verified(view.map_definitions.get(key, {}))
                    and view.map_definitions[key].get("surface") == "Mixed land/water"
                    for key, _ in view.movement_neighbors(site, {})):
                raise ValueError("An inland target must border a verified coastal hex. Count long-range guns only.")
        definitions = view.load_unit_definitions_lookup()
        changes = []
        available_gunnery = {}
        for uid in ship_ids:
            unit = view.units.get(uid)
            if (not unit or unit.get("naval_task_group") != group or unit["hex_key"] != tuple(before["site"])
                    or unit.get("naval_ammo_spent") or unit.get("naval_ngs_spent") or unit.get("naval_port_work")):
                raise ValueError("Every selected ship must be available and fully munitioned.")
            definition = definitions.get(unit["type_id"], {})
            profile = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            if definition.get("review_status") != "Verified" or profile.get("gunnery") in (None, "", "N/A", "Unknown"):
                raise ValueError("Review the ship's printed gunnery before using it for support.")
            if is_bombardment:
                protection = to_fraction(profile.get("protection"))
                if protection.denominator != 1:
                    raise ValueError("Review the bombarding ship's protection.")
                available_gunnery[uid] = damage_adjusted_gunnery({
                    "printed_gunnery": profile["gunnery"], "hull_hits": unit.get("naval_hits", 0), "ngs_spent": False,
                }, int(protection))
            changes.append({"unit_id": uid, "before": unit, "after": {**unit, "naval_ammo_spent": 1, "naval_ngs_spent": True}})
        if is_bombardment and to_fraction(gunnery) > sum(available_gunnery.values()):
            raise ValueError("Use no more than the selected ships' damage-adjusted gunnery.")
        enemy = "allied" if side == "axis" else "axis"
        row = {"window": window, "side": side, "site": list(site), "group_id": group, "before_group": before,
               "pre_spotted": group in NavalSpotting(view).spotted_groups(enemy),
               "after_group": after, "gunnery": str(gunnery), "spotted_gunnery": str(spotted_gunnery),
               "strength": str(strength), "ruling": ruling.strip(), "counter_changes": changes}
        if sea is not None:
            row["gunnery_sea"] = sea
        if bombardment:
            hits = row[f"{bombardment}_bombardment"] = bombardment_hits(bombardment, strength)
            if bombardment == "coastal_battery":
                row["battery_id"] = battery_id
        if allocations is not None:
            row["bombardments"] = allocations
            digits = iter(ground_faces) if ground_faces is not None else None
            for attack in allocations:
                if attack["target"] == "airbase":
                    self.apply_airbase_attack(attack, enemy, changes, digits)
            if any(attack["target"] == "ship_in_port" for attack in allocations):
                self.apply_port_attacks(row, port_fire, available_gunnery, naval_faces)
        pixmaps = {item["unit_id"]: face_pixmap(item["after"], view.counter_project_dir) for item in changes if item["after"]}
        if allocations is not None:
            result = f"{strength} bombardment points · {len(allocations)} allocated attacks"
        elif bombardment == "rail":
            result = f"{strength} bombardment points · {'rail break' if hits else 'rail intact'}"
        elif bombardment == "port":
            result = f"{strength} bombardment points · {hits} port hits"
        elif bombardment == "coastal_battery":
            result = f"{strength} bombardment points · {hits} hits on {view.units[battery_id]['name']}"
        else:
            result = f"{strength} combat gunnery factors"
        append_event(view.action_history, "naval_gunfire", row, f"{before['name']} · {result}")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row

    def apply_airbase_attack(self, attack, enemy, changes, ground_faces):
        from game.airbase_strike import allocate_based_aircraft_losses
        from game.airbases import available_airbase_hits, recorded_airbase

        view = self.view
        site = tuple(attack["site"])
        base = recorded_airbase(view, site)
        hits_before = available_airbase_hits(view, base)
        hits = min(attack["hits"], base["capacity"] + 1 - hits_before)
        candidates, losses = allocate_based_aircraft_losses(view, site, enemy, hits, ground_faces, {})
        combined = {}
        for loss in losses:
            uid = loss["unit_id"]
            combined[uid] = {"unit_id": uid, "before": combined.get(uid, loss)["before"], "after": loss["after"]}
        changes.extend(combined.values())
        attack.update(before_base=base, after_base={**base, "hits": base["hits"] + hits},
                      hits_before=hits_before, airbase_hits=hits, ground_candidates=candidates, ground_changes=losses)

    def apply_port_attacks(self, row, options, available, manual_faces):
        from game.naval_routes import naval_route_state
        from game.soviet_recovery import soviet_food_effects

        view = self.view
        firing = row["before_group"]
        states = self.groups.states()
        code_f = self.groups.floatplane_ships([view.units[uid] for uid in firing["members"]])
        sea = row.get("gunnery_sea")
        ship_bombardment_strength(row["bombardments"], available, code_f, firing["members"], sea=sea)
        if not isinstance(options, dict):
            raise ValueError("Review the spotting, gunnery modifiers and return fire for the ships in port.")
        anchors, edges = naval_route_state(view)
        history = view.action_history
        works = naval_facility_works(history["entries"][:history["cursor"]])
        base_routes = []
        for (site, name), _ in works.items():
            if name == "Naval base" and view.hexes.get(site, {}).get("owner_side") == row["side"] and site in anchors:
                route = bombardment_base_route(anchors[site], firing["zone"], edges)
                if route:
                    base_routes.append((route, site))
        if not base_routes:
            raise ValueError("Review a friendly naval base and an open route of at most six sea zones to the target port.")
        route, site = min(base_routes, key=lambda item: (len(item[0]), item[0], item[1]))
        row["port_firing"] = {"code_f": code_f, "available": {uid: str(value) for uid, value in available.items()},
                              "base": list(site), "route": route}
        year = view.turn_state["year"]
        famine = soviet_food_effects(view).famine
        contacts = NavalSpotting(view).spotted_groups(row["side"])
        dice = iter(manual_faces) if manual_faces is not None else None

        def roll(purpose):
            return view.dice_service.roll("1D10", purpose=purpose, manual_faces=[next(dice, None)] if dice is not None else None)

        victims, replying, damages, groups = {}, set(), defaultdict(int), {}
        carrier_orders = {}
        fired = {change["unit_id"]: change for change in row["counter_changes"]}
        for attack in row["bombardments"]:
            if attack["target"] != "ship_in_port":
                continue
            uid = attack["ship_id"]
            ship = view.units[uid]
            profile = self.hull_profile(ship)
            declaration = options.get(uid)
            if not isinstance(declaration, dict):
                raise ValueError("Review each ship's bombardment and response.")
            context = {"year": year, "sea": sea, "navy": declaration.get("navy"),
                       "radar": declaration.get("radar"), "soviet_famine": famine, "floatplane": declaration.get("floatplane")}
            if context["sea"] is None or context["navy"] is None:
                raise ValueError("Review the prevailing sea conditions and the firing navy.")
            gid = ship.get("naval_task_group")
            if not context["floatplane"] and gid not in contacts:
                raise ValueError("Spot the ship in port with Code F floatplanes or use an active contact before attacking.")
            shots = bombard_ship(attack["hits"], profile["protection"], context, roll)
            damages[uid] += sum(shot["hits"] + shot["critical_hits"] for shot in shots)
            victims[uid] = profile
            attack.update(ship_profile=profile, ship_before=ship, context=context, shots=shots,
                          spotting="floatplane" if context["floatplane"] else "contact")
            carrier_orders[uid] = (declaration.get("reply_navy"), declaration.get("defending_aircraft"))
            if gid:
                groups[gid] = states[gid]
            target = declaration.get("reply_to")
            if target is None:
                continue
            if (target not in available or not attack["hits"] or ship.get("naval_port_work") or ship.get("naval_readiness")
                    or ship.get("naval_ammo_spent", 0) >= MAGAZINE_CHARGES):
                raise ValueError("Return fire requires a ready ship actually targeted by the salvo and a firing enemy ship.")
            target_profile = self.hull_profile(view.units[target])
            from game.naval_transit import NavalTransit

            guns = NavalTransit(view).fire_profile(uid, target, view.load_unit_definitions_lookup())
            reply_context = {**context, "range": declaration.get("range"), "navy": declaration.get("reply_navy"),
                             "radar": declaration.get("reply_radar")}
            response = return_port_fire(profile, target_profile, guns, reply_context, roll, sea=sea)
            attack["reply"] = {"target": target, "target_profile": target_profile, "guns": guns,
                               "context": reply_context, **response}
            if response["permission"] == "S":
                replying.add(uid)
                victims[target] = target_profile
                damages[target] += response["hits"] + response["critical_hits"]
                order = (context["navy"], declaration.get("attacking_aircraft"))
                if target in carrier_orders and carrier_orders[target] != order:
                    raise ValueError("Use the same aircraft loss choice for a carrier receiving several replies.")
                carrier_orders[target] = order
        for uid, profile in victims.items():
            old = view.units[uid]
            firing_unit = fired[uid]["after"] if uid in fired else old
            after = transit_counter_result(firing_unit, profile, damages[uid], expend=uid in replying)
            if uid in fired:
                fired[uid]["after"] = after
            elif old != after:
                row["counter_changes"].append({"unit_id": uid, "before": old, "after": after})
        sunk = {change["unit_id"] for change in row["counter_changes"] if change["after"] is None}
        row["after_group"] = bombardment_survivors(row["after_group"], sunk)
        row["defending_groups"] = groups
        row["after_defending_groups"] = {gid: bombardment_survivors(state, sunk) for gid, state in groups.items()}
        loss_rows = self.carrier_losses(victims, damages, sunk, carrier_orders, year, famine, roll)
        if loss_rows:
            row["carrier_losses"] = loss_rows
            for loss in loss_rows:
                row["counter_changes"].extend(loss["changes"])

    def deck_aircraft(self, ship, *, airborne=None):
        from game.turn_handoff import roster

        if airborne is None:
            airborne = roster(self.view)
        return {uid: unit for uid, unit in self.view.units.items() if uid not in airborne
                and unit.get("naval_air_home") == ship and unit["hex_key"] is None and not unit.get("air_base")}

    def carrier_losses(self, victims, damages, sunk, orders, year, famine, roll):
        from game.cas_defense import damaged_aircraft
        from game.turn_handoff import roster
        from rules.air_operations import aircraft_wing_size
        from rules.carrier_air import DECK_TYPES, carrier_damage_check

        view = self.view
        affected = [uid for uid, rating in victims.items() if damages[uid] and rating["code"] in DECK_TYPES]
        if not affected:
            return []
        airborne = roster(view)
        if any(unit.get("deck_partner") and uid not in airborne
               and {unit.get("naval_air_home"), unit["deck_partner"]}.intersection(affected)
               for uid, unit in view.units.items()):
            raise ValueError("Review aircraft losses separately for a wing split across quarter-capacity decks.")
        definitions = view.load_unit_definitions_lookup()
        losses = []
        for ship in affected:
            navy, selected = orders[ship]
            aboard = self.deck_aircraft(ship, airborne=airborne)
            changes = []
            check = None
            if ship in sunk:
                changes = [{"unit_id": uid, "before": unit, "after": None} for uid, unit in aboard.items()]
            else:
                check = carrier_damage_check(year, navy, famine, roll("Damaged carrier aircraft loss"))
                if check["squadrons"] and aboard:
                    if selected is None and len(aboard) == 1:
                        selected, = aboard
                    if selected not in aboard:
                        raise ValueError("Choose the aircraft counter that takes the carrier's squadron loss.")
                    unit = aboard[selected]
                    definition = definitions[unit["type_id"]]
                    if not aircraft_wing_size(definition, view.effective_unit_face(unit)):
                        raise ValueError("Review the embarked aircraft's active face and strength.")
                    after = damaged_aircraft(view, definition, unit, 1)
                    changes = [{"unit_id": selected, "before": unit, "after": after}]
            losses.append({"ship": ship, "year": year, "navy": navy, "soviet_famine": famine,
                           "aboard": list(aboard), "check": check, "changes": changes})
        return losses
