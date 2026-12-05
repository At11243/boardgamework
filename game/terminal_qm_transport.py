"""Move a packed Supply Terminal with motorised or river Quartermasters."""

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.ground_movement import MotorBreakdown
from game.resource_logistics import qm_freight_issue
from rules.foundations import to_fraction
from rules.opening_setup import opening_movement_restriction
from rules.terminal_supply import (TERMINAL_QM_CARRIAGE, TERMINAL_QM_RIVER, explicitly_unlimited_qm, motorised_qm_faces,
                                   printed_qm_capacities, river_qm_faces, terminal_carrier_capacity,
                                   terminal_carrier_load, terminal_faces)
from rules.turn_sequence import phasing_side


def carried_terminal_for(view, uid):
    return next((unit for unit in view.units.values() if uid in unit.get(TERMINAL_QM_CARRIAGE, {})), None)


def shared_terminal_movement_issue(view, unit):
    if not unit:
        return ""
    if unit.get(TERMINAL_QM_CARRIAGE) or carried_terminal_for(view, unit["unit_id"]):
        return "Use Supply Terminal Transport to move the loaded carriers together or unload the terminal."
    return ""


class TerminalQMTransport:
    def __init__(self, view):
        self.view = view
        self.site = view.selected_hex_key
        self.side = phasing_side(view.turn_state)
        self.definitions = view.load_unit_definitions_lookup()

    def terminals(self):
        return {uid: unit for uid, unit in self.view.units.items()
                if unit["hex_key"] == self.site and not unit.get("entrained")
                and not unit.get("terminal_transit") and not unit.get("terminal_emplacement")
                and (faces := terminal_faces(self.definitions.get(unit["type_id"], {})))
                and faces.get("ST") == self.view.effective_unit_face(unit)
                and self.view.campaign_unit_side(self.definitions[unit["type_id"]], unit) == self.side}

    def carriers(self, *, terminal_id=None, unlimited=(), river=False):
        view = self.view
        carriers = {}
        for uid, unit in view.units.items():
            if unit["hex_key"] != self.site or unit.get("entrained") or unit.get("quartermaster_emplacement"):
                continue
            definition = self.definitions.get(unit["type_id"], {})
            faces = (river_qm_faces if river else motorised_qm_faces)(definition)
            if (not faces or faces["movement"] != view.effective_unit_face(unit)
                    or view.campaign_unit_side(definition, unit) != self.side
                    or view.counter_housed(unit) or view.overrun_movement_ended(unit)
                    or view.campaign_control_issue(definition) or opening_movement_restriction(unit, view.turn_state)
                    or qm_freight_issue(view, unit, "Supply Terminal", shared_terminal=True)):
                continue
            existing = carried_terminal_for(view, uid)
            if existing and existing["unit_id"] != terminal_id:
                continue
            printed = printed_qm_capacities(definition["ground"])
            if len(printed) > 1:
                continue
            if printed:
                rating = printed.pop()
            elif uid in unlimited or explicitly_unlimited_qm(definition["ground"]):
                rating = None
            else:
                continue
            try:
                terminal_carrier_capacity(rating, river=river)
            except ValueError:
                continue
            carriers[uid] = str(rating) if rating is not None else None
        return carriers

    def step_quotes(self, carrier_ids):
        view = self.view
        neighbors = dict(view.movement_neighbors(self.site, {}))
        quotes = {}
        for destination, edge in neighbors.items():
            if view.hexes.get(destination, {}).get("owner_side") != self.side:
                continue
            costs = {}
            for uid in carrier_ids:
                unit = view.units[uid]
                allowance, mode = view.counter_movement_allowance(unit)
                if mode != "Tactical":
                    break
                context = {"definitions": self.definitions, "mode": mode, "ezoi": {}, "shared_terminal": True}
                cost, estimated, reason = view.movement_edge_cost(unit, self.site, destination, edge, context)
                if (reason or estimated or cost > allowance - view.movement_points_spent(unit)
                        or view.lake_stop_issue(unit, destination, context=context)):
                    break
                costs[uid] = cost
            else:
                quotes[destination] = costs
        return quotes

    def river_destinations(self):
        from game.water_transport import WaterRoutes

        routes = WaterRoutes(self.view)
        if not routes.port(self.site):
            return ()
        return tuple(site for site, props in self.view.hexes.items()
                     if site != self.site and props.get("owner_side") == self.side and routes.port(site))

    def river_journey(self, manifest, destination, window, ruling, water_link):
        from game.supply_graph import SupplyGraph

        if not destination or destination not in self.river_destinations():
            raise ValueError("Choose a different verified friendly river port.")
        graph = SupplyGraph(self.view, next(iter(manifest)))
        path, split = graph.reviewed_river_route(self.site, destination, ruling, water_link=water_link, with_split=True,
                                                navigation_review=False)
        distance = len(path) + 2 * len(water_link)
        history = self.view.action_history
        spent = dict.fromkeys(manifest, 0)
        for entry in history["entries"][:history["cursor"]]:
            if entry["kind"] != TERMINAL_QM_CARRIAGE:
                continue
            row = entry["payload"]
            if row["window"] == window and "river_path" in row:
                for change in row["counter_changes"]:
                    if change["unit_id"] in spent:
                        spent[change["unit_id"]] += len(row["river_path"]) + 2 * len(row.get("water_link", ()))
        if any(mileage + distance > 120 for mileage in spent.values()):
            raise ValueError("The River Quartermasters have at most 120 river hexside equivalents this phase.")
        result = {"river_path": [[list(a), list(b)] for a, b in path]}
        if water_link:
            result.update(water_link=[list(site) for site in water_link], river_before=split)
        return result

    def perform(self, terminal_id, operation, *, carrier_ids=(), destination=None, unlimited=(), river=False,
                water_link=(), ruling):
        view = self.view
        window = view.movement_window()
        terminal = self.terminals().get(terminal_id)
        if (view.history_blocked() or view.turn_state["at_game_turn_start"] or not terminal
                or window[2] != "movement_ground_and_air" or not ruling.strip()
                or view.hexes.get(self.site, {}).get("owner_side") != self.side):
            raise ValueError("Choose a packed terminal in a friendly hex during Ground Movement and record the rule evidence.")
        prior = terminal.get(TERMINAL_QM_CARRIAGE)
        if prior:
            river = terminal.get(TERMINAL_QM_RIVER, False)
        if water_link and (not river or operation != "move"):
            raise ValueError("The reviewed water stretch belongs to a moving River Quartermaster group.")
        confirmed_unlimited = unlimited if prior is None else [uid for uid, rating in prior.items() if rating is None]
        candidates = self.carriers(terminal_id=terminal_id, unlimited=confirmed_unlimited, river=river)
        if operation == "release":
            interrupted = self.interrupted_carriers(prior)
            if not interrupted:
                raise ValueError("Choose a loaded terminal with a destroyed or separated carrier.")
            after = dict(terminal)
            after.pop(TERMINAL_QM_CARRIAGE)
            after.pop(TERMINAL_QM_RIVER, None)
            changes = [{"unit_id": terminal_id, "before": terminal, "after": after}]
            return self.record(operation, self.site, window, ruling, changes, river=river, interrupted=interrupted)
        if operation == "load" and prior is None:
            if not carrier_ids or len(set(carrier_ids)) != len(carrier_ids) or any(uid not in candidates for uid in carrier_ids):
                raise ValueError("Choose reviewed mobile Quartermasters with empty transport capacity at the terminal's hex.")
            manifest = {uid: candidates[uid] for uid in carrier_ids}
        elif operation in ("move", "unload") and prior is not None:
            manifest = prior
            if any(uid not in candidates or candidates[uid] != capacity for uid, capacity in manifest.items()):
                raise ValueError("The recorded Quartermasters must be present and eligible to handle the terminal.")
        else:
            raise ValueError("Begin with loading, then move or unload the loaded terminal.")
        if terminal_carrier_load(manifest, river=river) < 1:
            raise ValueError("Choose Quartermasters with enough combined capacity to carry one complete terminal.")
        if river:
            from game.water_transport import WaterRoutes

            if not WaterRoutes(view).port(self.site):
                raise ValueError("River Quartermasters handle a terminal at a verified friendly port.")
        evidence = {}
        if operation == "move" and river:
            evidence = self.river_journey(manifest, destination, window, ruling, water_link)
            charges = dict.fromkeys(manifest, 0)
        elif operation == "move":
            charges = self.step_quotes(manifest).get(destination)
            if not charges:
                raise ValueError("Choose a verified adjacent hex every carrier can reach with its remaining Tactical MPs.")
            for uid in manifest:
                if not MotorBreakdown(view).confirm(view.units[uid]):
                    return
            charges = self.step_quotes(manifest).get(destination)
            if not charges:
                raise ValueError("A recorded breakdown changed the carriers' remaining movement.")
        else:
            destination = self.site
            charges = dict.fromkeys(manifest, 0 if river else 5)
        changes = []
        after_terminal = dict(terminal)
        if operation == "load":
            after_terminal[TERMINAL_QM_CARRIAGE] = manifest
            if river:
                after_terminal[TERMINAL_QM_RIVER] = True
        elif operation == "unload":
            after_terminal.pop(TERMINAL_QM_CARRIAGE)
            after_terminal.pop(TERMINAL_QM_RIVER, None)
        order = max((unit["stack_order"] for unit in view.units.values() if unit["hex_key"] == destination), default=-1)
        for uid, charge in charges.items():
            before = view.units[uid]
            after = dict(before)
            if not river:
                allowance, mode = view.counter_movement_allowance(before)
                spent = view.movement_points_spent(before)
                if mode != "Tactical" or spent + charge > allowance:
                    raise ValueError(f"{before['name']} needs {charge} Tactical MPs for this operation.")
                previous = view.committed_movement(before) or {}
                after["ground_movement"] = {**previous, "window": window, "mode": mode,
                                              "spent": str(to_fraction(spent) + charge)}
            if operation == "move":
                order += 1
                after.update(hex_key=destination, stack_order=order)
            changes.append({"unit_id": uid, "before": before, "after": after, "mp": str(charge)})
        if operation == "move":
            after_terminal.update(hex_key=destination, stack_order=order + 1)
        changes.append({"unit_id": terminal_id, "before": terminal, "after": after_terminal})
        return self.record(operation, destination, window, ruling, changes, river=river, **evidence)

    def interrupted_carriers(self, manifest):
        return [uid for uid in manifest or {} if self.view.units.get(uid, {}).get("hex_key") != self.site]

    def record(self, operation, destination, window, ruling, changes, **details):
        view = self.view
        row = {"operation": operation, "site": list(self.site), "destination": list(destination),
               "side": self.side, "window": window, "ruling": ruling.strip(), "counter_changes": changes, **details}
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir) for change in changes}
        label = ("Released packed Supply Terminal after carrier interruption" if operation == "release"
                 else f"{operation.capitalize()} Supply Terminal by Quartermaster")
        append_event(view.action_history, TERMINAL_QM_CARRIAGE, row, f"{label} · {view.mapped_hex_reference(destination)}")
        sites = ({tuple(bank) for edge in row.get("river_path", ()) for bank in edge}
                 | {tuple(site) for site in row.get("water_link", ())})
        for site in sites - view.hexes.keys():
            view.hexes[site] = view.movement_hex_record(site)
        view.selected_hex_key = destination
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
