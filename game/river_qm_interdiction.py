"""Resolve a surface group intercepting a rated River Quartermaster's sea leg."""

from counters.counter_faces import face_pixmap, identified_face
from game.action_history import append_event
from game.naval_ice import naval_ice_state
from game.naval_routes import naval_route_state, naval_weather
from game.naval_transit import NavalTransit
from game.soviet_naval_maintenance import SovietNavalMaintenance
from game.sea_ice import reviewed_surface
from game.supply_graph import SupplyGraph
from game.supply_profiles import profile_at
from maps.sea_geometry import reviewed_sea_zone
from rules.naval_combat import critical_hits, fall_of_shot_fuel, gunnery_critical_required, gunnery_result, transit_weather_effects
from rules.naval_service import MAGAZINE_CHARGES
from rules.naval_spotting import floatplane_coverage, floatplane_drm, spotting_chart_modifiers, surface_spotting
from rules.river_qm_interdiction import RIVER_QM_INTERDICTION, river_qm_fire_plan
from rules.terminal_supply import river_qm_damage, river_qm_faces, river_qm_hull_capacity


class RiverQMInterdiction(NavalTransit):
    def quartermasters(self, group):
        view = self.view
        side = self.groups.group_side(group)
        definitions = view.load_unit_definitions_lookup()
        result = {}
        for uid, unit in view.units.items():
            if unit["hex_key"] is None or unit.get("entrained"):
                continue
            definition = definitions.get(unit["type_id"], {})
            owner = view.campaign_unit_side(definition, unit)
            if owner not in ("axis", "allied") or owner == side:
                continue
            faces = river_qm_faces(definition)
            if not faces:
                continue
            try:
                face = identified_face(unit, unit.get("face_assignment") or definition, view.counter_project_dir)
            except ValueError:
                continue
            if face == faces["OP"]:
                result[uid] = unit
        return result

    def exposures(self, water_link, zone):
        view = self.view
        anchors, _ = naval_route_state(view)
        for site in water_link:
            props = view.map_definitions.get(site, {})
            if reviewed_surface(view, site) != "Water" or props.get("water_body") == "Inland Lake":
                continue
            geo = reviewed_sea_zone(site, props)
            site_zone = anchors.get(site) or (geo or {}).get("name")
            if site_zone == zone:
                yield site

    def record(self, group, target, destination, water_link, firing, *, radar, spotting_drm, gunnery_drm,
               critical_drm, ruling, manual_faces=None):
        view, window = self.view, self.groups.require_window()
        before = self.groups.states().get(group)
        side = self.groups.group_side(group)
        unit = self.quartermasters(group).get(target)
        if (not unit or not before or before["port"] or group in self.groups.engagements()
                or before["fuel"] < 1 or not ruling.strip()
                or self.groups.needs_emergency([view.units.get(uid) for uid in before["members"]])
                or any(type(value) is not int for value in (spotting_drm, gunnery_drm, critical_drm))):
            raise ValueError("Select a fueled surface group at sea and a reviewed opposing operational River Quartermaster.")
        self.groups.check_side_order(side, window)
        history = view.action_history
        searches = [entry for entry in history["entries"][:history["cursor"]] if entry["kind"] == RIVER_QM_INTERDICTION
                    and entry["payload"]["window"][:2] == window[:2] and entry["payload"]["target"] == target]
        if any((row := entry["payload"])["window"] == window and row["group_id"] == group for entry in searches):
            raise ValueError("This group already searched for that River Quartermaster in this naval segment.")
        if not water_link:
            raise ValueError("Identify the River Quartermaster's operating route through open sea.")
        zone = before["zone"].upper()
        exposed = next(self.exposures(water_link, zone), None)
        if exposed is None:
            raise ValueError("The River Quartermaster route needs a reviewed open sea hex in the group's sea zone.")
        graph = SupplyGraph(view, target)
        qm = graph.element(target)
        source = unit["hex_key"]
        profile = profile_at(view, graph.nation, source)
        policy = profile["payload"] if profile else {}
        capacity = river_qm_hull_capacity(qm[3])
        if not capacity:
            raise ValueError("Review the SP rating or the River Quartermaster's unlimited supply authority.")
        route = graph.river_supply_link(source, destination, qm, policy, ruling, water_link=water_link)
        water = [list(site) for site in water_link]
        prior = next((entry for entry in reversed(searches) if (row := entry["payload"])["side"] == side
                      and row["spotted"] and row["water_link"] == water and row["zone"] == zone
                      and row["target_site"] == list(source) and row["destination"] == list(destination)), None)
        conditions = naval_weather(view, exposed, zone=zone)
        sea, weather = conditions.get("sea_condition"), conditions.get("weather")
        combat_range, _ = transit_weather_effects(weather, sea)
        if combat_range is None:
            raise ValueError("Verify the exposed sea hex's weather before resolving the engagement.")
        ships = self.ship_ratings(before)
        codes = {uid: ship["code"] for uid, ship in ships.items()}
        chart = spotting_chart_modifiers(view.turn_state["year"], sea, codes, radar)
        search = self.groups.search_modifier(group, window, zone)
        floats = floatplane_coverage(self.groups.entries(), group, window, zone, before["members"])
        winter_line = zone in naval_ice_state(view)[0]
        modifier = spotting_drm + search + floatplane_drm(floats) + sum(chart.values()) + 2 * (winter_line and weather == "G")
        surface_spotting(before["kind"], 1, modifier)
        if isinstance(firing, str):
            firing = [firing]
        if (not isinstance(firing, (list, tuple)) or not firing
                or any(not isinstance(uid, str) or uid not in ships or ships[uid]["ammo"] >= MAGAZINE_CHARGES
                       for uid in firing)):
            raise ValueError("Choose ordinary surface ships with ammunition to fire at the contact.")
        definitions = view.load_unit_definitions_lookup()
        assignments = [{"ship": ships[uid], "profile": self.fire_profile(uid, target, definitions)} for uid in firing]
        columns, interference = river_qm_fire_plan(assignments, target, codes, sea, combat_range)
        faces = iter(manual_faces) if manual_faces is not None else None

        def roll(purpose):
            values = None if faces is None else [next(faces, None)]
            return view.dice_service.roll("1D10", manual_faces=values, purpose=purpose)

        prepared = {"window": window, "group_id": group, "side": side, "before_group": before,
                    "target": target, "target_site": list(source), "destination": list(destination),
                    "water_link": water, "exposed": list(exposed),
                    "river_path": [[list(a), list(b)] for a, b in route], "zone": zone, "capacity": str(capacity),
                    "year": view.turn_state["year"], "weather": weather, "sea": sea, "spotting_drm": spotting_drm,
                    "radar": radar, "ship_codes": codes, "chart": chart, "search": search, "floatplanes": floats,
                    "winter_line": winter_line,
                    "fire_assignments": assignments, "interference_drm": interference, "range": combat_range,
                    "gunnery_drm": gunnery_drm, "critical_drm": critical_drm, "ruling": ruling.strip()}
        if prior:
            spotting_roll = None
            contact = {key: prior["payload"][key] for key in ("adjusted", "result", "spotted")}
            prepared["prior_contact"] = prior["action_id"]
        else:
            spotting_roll = roll("River Quartermaster convoy spotting")
            contact = surface_spotting(before["kind"], spotting_roll["value"], modifier)
        shots, changes, hits = [], [], 0
        after = before
        if contact["spotted"]:
            maintenance = SovietNavalMaintenance(view)
            maintenance.require_assigned(set(firing))
            maintenance.ledger.activity(set(firing), window[0], True)
            for column in columns:
                shot = roll("River Quartermaster naval gunnery")
                result, count = gunnery_result(column, 1, shot["value"], gunnery_drm + interference)
                critical = None
                if gunnery_critical_required(result, count, 1, codes[firing[0]], "RQM"):
                    critical = roll("River Quartermaster critical hit")
                    count += critical_hits(critical["value"], critical_drm, 1)
                shots.append({"column": column, "roll": shot, "result": result, "hits": count, "critical": critical})
                hits += count
            after = fall_of_shot_fuel(before, before, 1, ())
            for uid in firing:
                gunner = view.units[uid]
                changes.append({"unit_id": uid, "before": gunner,
                                "after": {**gunner, "naval_ammo_spent": ships[uid]["ammo"] + 1}})
            if hits:
                changes.append({"unit_id": target, "before": unit, "after": river_qm_damage(unit, capacity, 2 * hits)})
        row = {**prepared, "spotting_roll": spotting_roll, **contact, "shots": shots, "damage_sp": hits * 2,
               "after_group": after, "counter_changes": changes}
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                   for change in changes if change["after"]}
        append_event(view.action_history, RIVER_QM_INTERDICTION, row,
                     f"{unit['name']} · {hits} gunnery hit(s)" if contact["spotted"] else f"{unit['name']} · spotting failed")
        sites = {tuple(site) for edge in row["river_path"] for site in edge} | {tuple(site) for site in row["water_link"]}
        for site in sites - view.hexes.keys():
            view.hexes[site] = view.movement_hex_record(site)
        if changes:
            view.apply_combat_counter_snapshots(changes, "after", pixmaps)
            view.stack_changed.emit()
        view.history_changed.emit()
        return row
