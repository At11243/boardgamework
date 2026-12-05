"""Player Turn availability for aircraft at ordinary on-map airbases."""
from game.action_history import append_event
from game.airbases import (airbase_access_issue, available_airbase_hits, available_engineered_air_capacity,
                           AirbaseOperations, floatplane_base, muddy_runway_issue, recorded_airbase, tender_capacity)
from rules.air_operations import AIR_READINESS_PHASE, aircraft_wing_size, operational_air_capacity


class AirReadiness:
    def __init__(self, view, key):
        self.view = view
        self.key = key

    def available(self):
        return (self.key in self.view.hexes and not self.view.history_blocked()
                and self.view.movement_window()[2] == AIR_READINESS_PHASE)

    def aircraft(self):
        from game.air_transfer import winter_air_issue

        view = self.view
        definitions = view.load_unit_definitions_lookup()
        mud = (view.evaluate_hex_weather(self.key).get("value") or {}).get("mud")
        base_state = AirbaseOperations(view, self.key).initial() if mud else None
        for uid, unit in view.units.items():
            base = unit.get("air_base") or {}
            if (view.movement_window()[0] < unit.get("air_escape_until", 0)
                    or unit["hex_key"] != self.key or base.get("kind") != "airbase"
                    or tuple(base.get("hex_key") or ()) != self.key):
                continue
            definition = definitions.get(unit["type_id"], {})
            face = view.effective_unit_face(unit)
            size = aircraft_wing_size(definition, face)
            side = view.campaign_unit_side(definition)
            issue = winter_air_issue(view, self.key, definition, face)
            if not issue and base_state:
                ratings = definition.get("aircraft", {}).get(face, {})
                _, water = floatplane_base(view, self.key, ratings)
                if not water:
                    issue = muddy_runway_issue(view, self.key, base_state, facility=base.get("facility"))
            yield uid, unit["name"], side, size, issue

    def saved(self, side):
        turn = self.view.movement_window()[:2]
        history = self.view.action_history
        for entry in reversed(history["entries"][:history["cursor"]]):
            if entry["kind"] == "air_readiness":
                row = entry["payload"]
                if row["player_turn"] == turn and row["side"] == side and tuple(row["site"]) == self.key:
                    return row
        return None

    def rail_supply(self, nation, source):
        from game.supply_profiles import active_profile, require_profile_funding, supply_terms

        view = self.view
        profile = active_profile(view, nation, source)
        if profile["payload"]["system"] != "no_qm":
            raise ValueError("Choose a terminal using optional Overseas supply without Quartermasters (15.E).")
        require_profile_funding(view, nation, source, "air")
        trace = view.trace_counter_supply(None, source, site_nation=nation, target_override=self.key,
                                          route_kind="rsr", allowance=40, profile_leg=True)
        if not trace.found:
            raise ValueError(f"The airbase needs to be on the terminal's verified RSR.\n{trace.report}")
        _, network = supply_terms(view, profile, "rsr_st", trace.path, "General", {}, 0, general_purpose="air")
        return {"source": list(source), "nation": nation, "network": network, "path": [list(site) for site in trace.path]}

    def qm_supply(self, nation, source):
        """Air-funded motorised and river supply under R16a 15.D.1.d, printed p116 / PDF p118."""
        from game.resource_logistics import ResourceLogistics
        from game.supply_profiles import active_profile, require_profile_funding

        view = self.view
        profile = active_profile(view, nation, source)
        if profile["payload"]["system"] not in ("qm", "exception"):
            raise ValueError("Choose a terminal using standard or reviewed regional Quartermaster supply (15.D and 15.F).")
        require_profile_funding(view, nation, source, "air")
        route = ResourceLogistics(view).overseas_qm_route(profile, self.key, receiving_bank=True)
        if not route:
            raise ValueError("The airbase needs a verified Quartermaster supply route from the terminal.")
        return {"source": list(source), "nation": nation, **route}

    def continental_supply(self, nation, source):
        """Direct Continental airbase MSR, R16a 15.B.4 and 15.C.5, printed pp114, 116."""
        from game.national_supply import national_supply_status

        view = self.view
        side = view.campaign_unit_side({"nationality": nation})
        if (national_supply_status(view, nation, source, side, general_supply=True) or (None,))[0] != "eligible":
            raise ValueError("Choose a verified eligible National Supply Source for this airbase.")
        trace = view.trace_counter_supply(None, source, national_source=True, site_nation=nation,
                                          target_override=self.key, allowance=6)
        if not trace.found or not trace.loc_path:
            raise ValueError(f"The airbase needs a verified six-point MSR from a Continental LOC.\n{trace.report}")
        return {"source": list(source), "nation": nation, "loc": list(map(list, trace.loc_path)),
                "msr": list(map(list, trace.path)), "cost": str(trace.cost)}

    def launch_supply(self, ready):
        from game.national_supply import national_supply_status
        from game.supply_profiles import emplaced_terminal
        from rules.sides import nationality_key

        continental, qm = ready.get("continental_supply"), ready.get("qm_supply")
        supply = continental or qm or ready.get("rail_supply")
        if not supply:
            return ready
        view, source = self.view, tuple(supply["source"])
        nation = supply.get("nation")
        if not nation:
            definitions = view.load_unit_definitions_lookup()
            nations = {nationality_key(definitions.get(view.units[uid]["type_id"], {}).get("nationality") or "")
                       for row in ready["aircraft"] if (uid := row["unit_id"]) in view.units}
            if len(nations) != 1 or not all(nations):
                raise ValueError("Review the supplying nation for this airbase's recorded Overseas railway.")
            nation = nations.pop()
        try:
            verify = self.continental_supply if continental else self.qm_supply if qm else self.rail_supply
            verify(nation, source)
        except ValueError as error:
            source_live = ((national_supply_status(view, nation, source, ready["side"], general_supply=True) or (None,))[0]
                           == "eligible" if continental else emplaced_terminal(view, nation, source))
            if source_live:
                los = view.trace_counter_supply(None, source, site_nation=nation, target_override=self.key,
                                                route_kind="los", profile_leg=True)
                if los.los_path:
                    return {**ready, "supply_status": "continental_overextended" if continental else "overseas_overextended"}
            raise ValueError(f"Review the airbase's supply and isolation before launching. {error}") from error
        return ready

    def record(self, side, selected, capacity, hits, *, ruling, supply_status=None, rail_source=None, national_source=None):
        from game.air_quartermaster import runway_reservation

        if not self.available():
            raise ValueError("Record air availability during Initial Phase Air Pool Balancing.")
        view = self.view
        if side not in ("axis", "allied"):
            raise ValueError("Select the side using this airbase.")
        controller, claimant = view.assess_hex_occupation(self.key)
        control = controller or claimant or view.hexes[self.key].get("owner_side")
        if control is not None and control != side:
            raise ValueError("The selected side needs control of the airbase.")
        state = recorded_airbase(view, self.key)
        if state:
            if state["side"] != side or state.get("capture_turn") == view.movement_window()[:2]:
                raise ValueError(airbase_access_issue(view, self.key, side))
            if (capacity, hits) != (state["capacity"], available_airbase_hits(view, state)):
                raise ValueError("Use the recorded airbase capacity and damage for this availability review.")
        roster = {uid: (size, winter_issue) for uid, _, allegiance, size, winter_issue in self.aircraft()
                  if allegiance == side}
        if not roster or any(uid not in roster or roster[uid][0] is None for uid in selected):
            raise ValueError("Select based aircraft with reviewed faces, sides, and sizes.")
        for uid in selected:
            if winter_issue := roster[uid][1]:
                raise ValueError(winter_issue)
        units = {uid: size for uid, (size, _) in roster.items()}
        mud = (view.evaluate_hex_weather(self.key).get("value") or {}).get("mud")
        initial = AirbaseOperations(view, self.key).initial() if mud and not state else None
        capacity_state = state
        if mud and not capacity_state:
            capacity_state = ({**initial, "hits": hits} if initial and initial["capacity"] == capacity
                              else {"side": side, "capacity": capacity, "hits": hits})
        launch_capacity = (available_engineered_air_capacity(view, self.key, capacity_state, supply_status)
                           if capacity_state else operational_air_capacity(capacity, hits, supply_status))
        launch_capacity -= runway_reservation(view, self.key, launch_capacity)
        definitions = view.load_unit_definitions_lookup()
        rail_supply, qm_supply, continental_supply = {}, {}, {}
        if rail_source is not None and national_source is not None:
            raise ValueError("Choose one supply source for the airbase.")
        if rail_source is not None or national_source is not None:
            from game.supply_profiles import active_profile
            from rules.sides import nationality_key

            nations = {nationality_key(definitions[view.units[uid]["type_id"]].get("nationality") or "")
                       for uid in (selected or units)}
            if supply_status != "in_supply" or len(nations) != 1 or not all(nations):
                raise ValueError("A supply route review needs an in-supply finding for aircraft of one nation.")
            nation = nations.pop()
            if national_source is not None:
                continental_supply = self.continental_supply(nation, national_source)
            else:
                profile = active_profile(view, nation, rail_source)
                if profile["payload"]["system"] in ("qm", "exception"):
                    qm_supply = self.qm_supply(nation, rail_source)
                else:
                    rail_supply = self.rail_supply(nation, rail_source)
        towed, floatplanes = set(), set()
        for uid in selected:
            unit = view.units[uid]
            ratings = definitions[unit["type_id"]].get("aircraft", {}).get(view.effective_unit_face(unit), {})
            if ratings.get("aircraft_type_code") == "G":
                towed.add(uid)
            issue, port = floatplane_base(view, self.key, ratings)
            if issue:
                raise ValueError(issue)
            if port:
                floatplanes.add(uid)
            elif mud:
                base = unit.get("air_base") or {}
                if issue := muddy_runway_issue(view, self.key, capacity_state, facility=base.get("facility")):
                    raise ValueError(issue)
        if sum(units[uid] for uid in selected if uid not in towed | floatplanes) > launch_capacity:
            raise ValueError(f"The selected aircraft exceed the airbase's {launch_capacity} wing launch capacity.")
        water_capacity = tender_capacity(view, self.key, side) if state and state.get("water_tender") else None
        if water_capacity is not None and sum(units[uid] for uid in floatplanes) > water_capacity:
            raise ValueError("Select at most one reviewed squadron per DAV present.")
        append_event(view.action_history, "air_readiness", {
            "site": list(self.key), "side": side, "player_turn": view.movement_window()[:2],
            "capacity": capacity, "hits": hits, "ruling": ruling.strip(),
            **({"water_only": True} if state and state.get("water_only") else {}),
            **({"water_capacity": str(water_capacity)} if water_capacity is not None else {}),
            **({"supply_status": supply_status} if supply_status is not None else {}),
            **({"rail_supply": rail_supply} if rail_supply else {}),
            **({"qm_supply": qm_supply} if qm_supply else {}),
            **({"continental_supply": continental_supply} if continental_supply else {}),
            "aircraft": [{"unit_id": uid, "wings": str(units[uid]), **({"towed": True} if uid in towed else {}),
                          **({"port_floatplane": True} if uid in floatplanes else {})}
                         for uid in selected],
        }, f"{view.mapped_hex_reference(self.key)} · {side.title()} air readiness · {len(selected)} aircraft")
        view.history_changed.emit()
