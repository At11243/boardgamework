"""Recorded surface task-group spotting and reciprocal spotting."""
from game.action_history import append_event
from game.naval_routes import naval_route_state, naval_weather
from game.naval_task_groups import NavalTaskGroups
from maps.mapping_fields import terrain_component_verified
from rules.naval_intelligence import NavalIntelligenceContacts
from rules.naval_combat import SURFACE_SHIPS
from rules.river_qm_interdiction import RIVER_QM_INTERDICTION
from rules.naval_spotting import (CoastalWatchContacts, coastal_watcher_result, floatplane_coverage, floatplane_drm,
                                 spotting_chart_modifiers, surface_spotting)
from rules.turn_sequence import phasing_side


class NavalSpotting:
    def __init__(self, view):
        self.view = view
        self.groups = NavalTaskGroups(view)

    def attempts(self):
        history = self.view.action_history
        return [entry["payload"] for entry in history["entries"][:history["cursor"]] if entry["kind"] == "naval_spotting"]

    def watcher_leg(self, group):
        view = self.view
        history = view.action_history
        ledger = CoastalWatchContacts(history["entries"][:history["cursor"]])
        leg = ledger.eligible_leg(group, view.movement_window())
        if leg and leg["payload"]["side"] == phasing_side(view.turn_state):
            return leg
        return None

    def record_watchers(self, group, site, *, ruling, sea=None, german=False, modifier=0, manual_faces=None):
        view, window = self.view, self.groups.require_window()
        leg = self.watcher_leg(group)
        if not leg or not ruling.strip():
            raise ValueError("Review a phasing task group's latest entry into a sea zone before recording watchers.")
        destination = leg["payload"]["after_group"]
        zone = leg["payload"]["zones"][-1].strip().upper()
        side = "allied" if leg["payload"]["side"] == "axis" else "axis"
        props = view.map_definitions.get(site, {})
        if (view.hexes.get(site, {}).get("owner_side") != side or not terrain_component_verified(props)
                or props.get("surface") not in ("Land", "Mixed land/water")):
            raise ValueError("Choose verified land or coastal terrain that belongs to the observing side.")
        anchors, _ = naval_route_state(view)
        if site in anchors and anchors[site] != zone:
            raise ValueError("The watchers' recorded coast is in another sea zone.")
        target_site = tuple(destination["site"])
        sea = self.recorded_sea(destination) or sea
        year, month = view.turn_state["year"], view.turn_state["month"]
        weather_zone = view.map_definitions.get(target_site, {}).get("weather_zone")
        coastal_watcher_result(year, month, weather_zone, sea, german, modifier, 1)
        die = view.dice_service.roll("1D10", purpose="Coastal Watchers spotting", manual_faces=manual_faces)
        result = coastal_watcher_result(year, month, weather_zone, sea, german, modifier, die["value"])
        append_event(view.action_history, "coastal_watch", {
            "group_id": group, "window": window, "leg_id": leg["action_id"], "zone": zone,
            "side": side, "site": list(site), "ruling": ruling.strip(), "year": year, "month": month,
            "weather_zone": weather_zone, "sea": sea, "german": german, "modifier": modifier, "roll": die, **result,
        }, f"Coastal Watchers · {destination['name']} · {result['result']}")
        view.history_changed.emit()
        return result

    def candidates(self, spotter):
        models = self.groups.states()
        source = models.get(spotter)
        if source is None or not any(kind in source["kind"] for kind in ("Task Force", "Battle Group")):
            return {}
        window = self.view.movement_window()
        history = self.groups.entries()
        sides = {row["group_id"]: row["side"] for row in history}
        visited = {zone.upper() for row in history if row["group_id"] == spotter and row["window"] == window for zone in row["zones"]}
        if not source["port"]:
            visited.add(source["zone"].upper())
        tried = {row["target"] for row in self.attempts() if row["spotter"] == spotter and row["window"] == window}
        return {key: state for key, state in models.items() if sides[key] != sides[spotter] and key not in tried
                and not state["port"] and state["zone"].upper() in visited}

    def extended_candidates(self, spotter):
        models = self.groups.states()
        source = models.get(spotter)
        if not source or source["port"] or "Task Force" not in source["kind"]:
            return {}
        codes = self.groups.ship_codes([self.view.units[uid] for uid in source["members"]])
        if sum(code in SURFACE_SHIPS for code in codes) < 10:
            return {}
        window = self.view.movement_window()
        visited = {source["zone"].upper()}
        for row in self.groups.entries():
            if row["group_id"] == spotter and row["window"] == window:
                visited.update(zone.upper() for zone in row["zones"])
        _, edges = naval_route_state(self.view)
        adjacent = {zone for edge, opened in edges.items() if opened and edge & visited for zone in edge - visited}
        attempts = [row for row in self.attempts() if row["spotter"] == spotter and row["window"] == window]
        chosen = next((row["zone"].upper() for row in attempts if "extended_search" in row), None)
        if chosen:
            adjacent.intersection_update({chosen})
        tried = {row["target"] for row in attempts}
        side = self.groups.group_side(spotter)
        return {uid: group for uid, group in models.items() if not group["port"] and group["members"] and uid not in tried
                and group["zone"].upper() in adjacent and self.groups.group_side(uid) != side}

    def recorded_sea(self, target_state):
        conditions = naval_weather(self.view, tuple(target_state["site"]), zone=target_state.get("zone"))
        return conditions.get("sea_condition")

    def record(self, spotter, target, modifier, *, reciprocal_modifier=None, ruling, manual_faces=None,
               sea=None, radar=None, reciprocal_radar=False, extended=False):
        """A reviewed radar flag opts into chart calculation. Older callers pass the full base DRM."""
        view = self.view
        window = self.groups.require_window()
        models = self.groups.states()
        candidates = self.extended_candidates(spotter) if extended else self.candidates(spotter)
        if not ruling.strip() or target not in candidates:
            raise ValueError("Choose an untried opposing group at sea in a zone this group occupies or has just traversed.")
        if extended and reciprocal_modifier is not None:
            raise ValueError("Resolve any reciprocal sighting for the adjacent-zone search separately.")
        source = models[spotter]
        target_state = models[target]
        side = self.groups.group_side(spotter)
        surface_spotting(source["kind"], 1, modifier)
        zone = target_state["zone"]
        search = 0 if extended else self.groups.search_modifier(spotter, window, zone)
        routes = self.groups.entries()
        floats = floatplane_coverage(routes, spotter, window, zone.upper(), source["members"])
        from game.naval_ice import naval_ice_state

        winter = zone.upper() in naval_ice_state(view)[0]
        winter_weather = naval_weather(view, tuple(target_state["site"]), zone=zone).get("weather") if winter else None
        ice_drm = 2 if winter_weather == "G" else 0
        if reciprocal_modifier is not None:
            if "Task Force" not in source["kind"]:
                raise ValueError("This reciprocal check applies when a Naval Task Force attempts spotting.")
            surface_spotting(target_state["kind"], 1, reciprocal_modifier)
        if manual_faces is not None and len(manual_faces) != 1 + (reciprocal_modifier is not None):
            raise ValueError("Provide one die for each spotting attempt.")
        evidence, charts = {}, [{}, {}]
        if radar is not None:
            year = view.turn_state["year"]
            sea = self.recorded_sea(target_state) or sea
            evidence = {"year": year, "sea": sea}
            for index, (state, equipped) in enumerate(((source, radar), (target_state, reciprocal_radar))):
                if index and reciprocal_modifier is None:
                    continue
                uids = state["members"]
                if any(uid not in view.units for uid in uids):
                    raise ValueError("Review the current spotting group manifest.")
                ships = dict(zip(uids, self.groups.ship_codes([view.units[uid] for uid in uids])))
                charts[index] = {"ships": ships, "radar": equipped, "drms": spotting_chart_modifiers(year, sea, ships, equipped)}
        first = view.dice_service.roll("1D10", purpose="Naval task-group spotting",
                                      manual_faces=None if manual_faces is None else [manual_faces[0]])
        result = surface_spotting(source["kind"], first["value"],
                                  modifier + search + ice_drm + floatplane_drm(floats) + sum(charts[0].get("drms", {}).values()))
        reciprocal = None
        if reciprocal_modifier is not None:
            roll = view.dice_service.roll("1D10", purpose="Reciprocal naval spotting",
                                         manual_faces=None if manual_faces is None else [manual_faces[1]])
            transited = any(row["group_id"] == spotter and row["window"] == window and not row.get("hold")
                            and target_state["zone"].upper() in {zone.upper() for zone in row["zones"]}
                            for row in self.groups.entries())
            failed_transit = (not result["spotted"] and side == phasing_side(view.turn_state)
                              and "Task Force" in target_state["kind"] and transited)
            counter_search = self.groups.search_modifier(target, window, zone)
            counter_floats = floatplane_coverage(routes, target, window, zone.upper(), target_state["members"])
            reciprocal = {"kind": target_state["kind"], "roll": roll, "modifier": reciprocal_modifier,
                          "search_modifier": counter_search,
                          **({"floatplane_ships": counter_floats} if counter_floats else {}),
                          "failed_transit": failed_transit,
                          **surface_spotting(target_state["kind"], roll["value"],
                                            reciprocal_modifier + counter_search + ice_drm + floatplane_drm(counter_floats)
                                            + sum(charts[1].get("drms", {}).values()),
                                            reciprocal=True, failed_transit=failed_transit)}
            if charts[1]:
                reciprocal["chart"] = charts[1]
        if evidence:
            evidence["chart"] = charts[0]
        append_event(view.action_history, "naval_spotting", {
            "spotter": spotter, "target": target, "window": window, "side": side, "zone": target_state["zone"],
            "kind": source["kind"], "roll": first, "modifier": modifier, "search_modifier": search,
            **({"floatplane_ships": floats} if floats else {}),
            "ruling": ruling.strip(), "reciprocal": reciprocal,
              **({"winter_line_weather": winter_weather} if winter else {}),
              **({"extended_search": dict(zip(source["members"], self.groups.ship_codes(
                  [view.units[uid] for uid in source["members"]])))} if extended else {}),
            **evidence, **result,
        }, f"{source['name']} {'spotted' if result['spotted'] else 'failed to spot'} {target_state['name']}")
        view.history_changed.emit()
        return result, reciprocal

    def spotted_groups(self, side):
        from game.naval_air_spotting import contacts
        from game.submarine_patrol import patrol_rows
        from rules.submarine_patrol import shadow_contacts

        turn = self.view.movement_window()[:2]
        spotted = set()
        sides = {row["group_id"]: row["side"] for row in self.groups.entries()}
        states = self.groups.states()
        history = self.view.action_history
        for entry in history["entries"][:history["cursor"]]:
            if entry["kind"] not in ("naval_spotting", "naval_transit", "naval_division_round", "naval_division_split", "naval_reorganize", "naval_gunfire", "convoy_engagement",
                                    "amphibious_evacuation", RIVER_QM_INTERDICTION):
                continue
            row = entry["payload"]
            if row["window"][:2] != turn:
                continue
            if entry["kind"] == "naval_spotting":
                if row["side"] == side and row["spotted"]:
                    spotted.add(row["target"])
                if row["side"] != side and (row.get("reciprocal") or {}).get("spotted"):
                    spotted.add(row["spotter"])
            elif entry["kind"] == "amphibious_evacuation":
                if (row["operation"] == "embark" and row["side"] != side
                        and states.get(row["group_id"], {}).get("site") == row["before_group"]["site"]):
                    spotted.add(row["group_id"])
            elif entry["kind"] == "naval_gunfire":
                if row["side"] != side:
                    spotted.add(row["group_id"])
            elif entry["kind"] == RIVER_QM_INTERDICTION:
                if (row["side"] != side and row["spotted"]
                        and (not row["damage_sp"] or row["counter_changes"][-1]["after"] is not None)):
                    spotted.add(row["group_id"])
            elif entry["kind"] == "convoy_engagement":
                attacker, convoy = row["groups"]
                if sides[convoy] == side and row["after_groups"][1]["members"]:
                    spotted.add(attacker)
            elif entry["kind"] in ("naval_reorganize", "naval_division_split"):
                if spotted.intersection(row["before_groups"]):
                    spotted.difference_update(row["before_groups"])
                    spotted.update(row["after_groups"])
            elif entry["kind"] == "naval_division_round":
                spotted.update(gid for gid in row["fighting"] if sides[gid] != side)
                if row["round"] > 1:
                    spotted.update(gid for gid in row["gone"] if sides[gid] != side)
            elif row["status"] == "engaged" or row["shots"]:
                for index, uid in enumerate(row["groups"]):
                    if sides[uid] == side and row["after_groups"][index]["members"]:
                        spotted.add(row["groups"][1 - index])
        watchers = CoastalWatchContacts(history["entries"][:history["cursor"]])
        spotted.update(group for observer, group in watchers.contacts if observer == side)
        spotted.update(contacts(history["entries"][:history["cursor"]], turn, side).intersection(states))
        nim = NavalIntelligenceContacts(history["entries"][:history["cursor"]])
        spotted.update(group for group in sides if nim.spotted(turn, side, group))
        spotted.update(shadow_contacts(patrol_rows(self.view), self.view.movement_window(), side).intersection(states))
        return spotted
