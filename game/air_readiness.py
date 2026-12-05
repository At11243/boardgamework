"""Player Turn availability for aircraft at ordinary on-map airbases."""
from game.action_history import append_event
from game.airbases import (airbase_access_issue, available_airbase_hits, available_engineered_air_capacity,
                           floatplane_base, recorded_airbase, tender_capacity)
from rules.air_operations import AIR_READINESS_PHASE, aircraft_wing_size, operational_air_capacity


class AirReadiness:
    def __init__(self, view, key):
        self.view = view
        self.key = key

    def available(self):
        return (self.key in self.view.hexes and not self.view.history_blocked()
                and self.view.movement_window()[2] == AIR_READINESS_PHASE)

    def aircraft(self):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        for uid, unit in view.units.items():
            base = unit.get("air_base") or {}
            if (view.movement_window()[0] < unit.get("air_escape_until", 0)
                    or unit["hex_key"] != self.key or base.get("kind") != "airbase"
                    or tuple(base.get("hex_key") or ()) != self.key):
                continue
            definition = definitions.get(unit["type_id"], {})
            size = aircraft_wing_size(definition, view.effective_unit_face(unit))
            side = view.campaign_unit_side(definition)
            yield uid, unit["name"], side, size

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

    def launch_supply(self, ready):
        from game.supply_profiles import emplaced_terminal
        from rules.sides import nationality_key

        supply = ready.get("rail_supply")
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
            self.rail_supply(nation, source)
        except ValueError as error:
            if emplaced_terminal(view, nation, source):
                los = view.trace_counter_supply(None, source, site_nation=nation, target_override=self.key,
                                                route_kind="los", profile_leg=True)
                if los.los_path:
                    return {**ready, "supply_status": "overseas_overextended"}
            raise ValueError(f"Review the airbase's supply and isolation before launching. {error}") from error
        return ready

    def record(self, side, selected, capacity, hits, *, ruling, supply_status=None, rail_source=None):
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
        units = {uid: size for uid, _, allegiance, size in self.aircraft() if allegiance == side}
        if not units or any(units.get(uid) is None for uid in selected):
            raise ValueError("Select based aircraft with reviewed faces, sides, and sizes.")
        launch_capacity = (available_engineered_air_capacity(view, self.key, state, supply_status) if state
                           else operational_air_capacity(capacity, hits, supply_status))
        definitions = view.load_unit_definitions_lookup()
        rail_supply = {}
        if rail_source is not None:
            from rules.sides import nationality_key

            nations = {nationality_key(definitions[view.units[uid]["type_id"]].get("nationality") or "")
                       for uid in (selected or units)}
            if supply_status != "in_supply" or len(nations) != 1 or not all(nations):
                raise ValueError("An Overseas railway review needs an in-supply finding for aircraft of one nation.")
            rail_supply = self.rail_supply(nations.pop(), rail_source)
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
            "aircraft": [{"unit_id": uid, "wings": str(units[uid]), **({"towed": True} if uid in towed else {}),
                          **({"port_floatplane": True} if uid in floatplanes else {})}
                         for uid in selected],
        }, f"{view.mapped_hex_reference(self.key)} · {side.title()} air readiness · {len(selected)} aircraft")
        view.history_changed.emit()
