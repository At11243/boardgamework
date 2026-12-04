"""Initial Phase intelligence and optional assignment of a port watch."""
from game.action_history import append_event
from game.naval_spotting import NavalSpotting
from game.naval_task_groups import NavalTaskGroups
from rules.naval_intelligence import NIM_AGENCIES, NIM_PHASE, NavalIntelligenceContacts, nim_kind, nim_result, nim_submarine_allowance
from rules.turn_sequence import phasing_side


class NavalIntelligence:
    def __init__(self, view):
        self.view = view
        self.groups = NavalTaskGroups(view)

    def ledger(self):
        history = self.view.action_history
        return NavalIntelligenceContacts(history["entries"][:history["cursor"]])

    def current_searches(self):
        window = self.view.movement_window()
        ledger = self.ledger()
        return {row["agency"]: (uid, row) for uid, row in ledger.searches.items()
                if row["window"] == window and ledger.active(uid, window)}

    def agencies(self):
        state = self.view.turn_state
        side = phasing_side(state)
        return {agency: label for agency, (label, observer, _) in NIM_AGENCIES.items()
                if side == observer and 1941 <= state["year"] <= 1943 and (agency != "ussr" or state["year"] == 1943)}

    def _require_initial_phase(self, ruling):
        view = self.view
        window = view.movement_window()
        if window[2] != NIM_PHASE or view.history_blocked() or not view.board_records or not ruling.strip():
            raise ValueError("Use Naval Intelligence in Initial Administration and record the reviewed evidence.")
        return window, phasing_side(view.turn_state)

    def search(self, agency, *, ruling, manual_faces=None):
        view = self.view
        window, side = self._require_initial_phase(ruling)
        year, month = view.turn_state["year"], view.turn_state["month"]
        nim_result(agency, side, year, month, 1)
        if agency in self.current_searches():
            raise ValueError("That intelligence service has already rolled this Initial Phase.")
        die = view.dice_service.roll("1D10", purpose="Naval National Intelligence Means", manual_faces=manual_faces)
        result = nim_result(agency, side, year, month, die["value"])
        self._record("naval_nim", {"window": window, "side": side, "agency": agency, "year": year, "month": month,
                                   "ruling": ruling.strip(), "roll": die, **result,
                                   "submarine_allowance": nim_submarine_allowance(agency, year, result["result"])},
                     f"Naval intelligence · {NIM_AGENCIES[agency][0]} · {result['result']}")
        return result

    def targets(self, category, side):
        if category == "submarine":
            from game.submarine_patrol import frozen_port, patrol_book

            states, pairs = patrol_book(self.view)
            window, ledger = self.view.movement_window(), self.ledger()
            candidates = {}
            for uid, state in states.items():
                if not state["active"] or state["side"] == side or uid in pairs.values():
                    continue
                members = [uid, pairs[uid]] if uid in pairs else [uid]
                if (ledger.submarine_contact(window, side, members)
                        or any(frozen_port(self.view, tuple(states[member]["home"])) for member in members)):
                    continue
                names = " + ".join(self.view.units[member]["name"] for member in members)
                candidates[uid] = {"name": f"{names} | {state['zone']}", "members": members, "zone": state["zone"]}
            return candidates
        spotted = NavalSpotting(self.view).spotted_groups(side)
        sides = {row["group_id"]: row["side"] for row in self.groups.entries()}
        return {uid: state for uid, state in self.groups.states().items()
                if state["members"] and sides[uid] != side and uid not in spotted and nim_kind(state) == category}

    def assign(self, search_id, category, *, ruling, group=None, site=None):
        window, side = self._require_initial_phase(ruling)
        targets = self.targets(category, side)
        if category == "submarine":
            if group not in targets:
                raise ValueError("Choose an eligible unspotted opposing submarine patrol.")
            target = targets[group]
            action = {"operation": "submarine", "patrol": target["members"], "zone": target["zone"]}
            name = target["name"]
        elif group is not None:
            if group not in targets:
                raise ValueError("Choose an unspotted group of the allotted type on the opposing side.")
            action = {"operation": "group", "group_id": group}
            name = targets[group]["name"]
        else:
            enemy = "axis" if side == "allied" else "allied"
            if targets or not self.groups.verified_port(site, enemy):
                raise ValueError("Use a verified enemy port only when no suitable group is available.")
            action = {"operation": "port", "site": list(site)}
            name = self.view.mapped_hex_reference(site)
        self._record("nim_contact", {"window": window, "side": side, "search_id": search_id,
                                     "category": category, "ruling": ruling.strip(), **action},
                     f"Naval intelligence assignment · {name}")

    def port_watches(self, group):
        return self.ledger().watches_for(group, self.view.movement_window())

    def claim(self, group, watch_id):
        window = self.groups.require_window()
        watch = self.port_watches(group).get(watch_id)
        if not watch:
            raise ValueError("Choose a watch at the newly departing task group's port.")
        self._record("nim_contact", {
            "window": window, "side": watch["side"], "search_id": watch["search_id"], "category": watch["category"],
            "operation": "departing", "group_id": group, "watch_id": watch_id, "site": watch["site"],
            "ruling": "The observing side assigned its port watch to the departing group.",
        }, "Naval intelligence spotted a departing group")

    def _record(self, kind, row, description):
        append_event(self.view.action_history, kind, row, description)
        self.view.history_changed.emit()
