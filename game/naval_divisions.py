"""Campaign orchestration for independent surface divisions."""

from uuid import uuid4

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.naval_ice import naval_ice_state
from game.naval_spotting import NavalSpotting
from game.naval_transit import NavalTransit
from game.soviet_naval_maintenance import SovietNavalMaintenance
from game.soviet_recovery import soviet_food_effects
from rules.convoy_scatter import scatter_gunnery
from rules.foundations import to_fraction
from rules.naval_combat import maneuver_efficiencies, transit_weather_effects
from rules.naval_divisions import (
    DIVISION_ROUND, DIVISION_SPLIT, convoy_screens, damaged_split_ships, divisions_for_round, run_division_round,
)
from rules.naval_task_groups import reorganized_groups
from rules.naval_night import night_opening, polar_night_check
from rules.naval_service import MAGAZINE_CHARGES
from rules.soviet_naval_maintenance import activity_ships


class NavalDivisions:
    def __init__(self, view):
        self.view = view
        self.transit = NavalTransit(view)
        self.groups = self.transit.groups

    def current(self, group):
        row = self.groups.engagements().get(group)
        return row if row and "engagement" in row else None

    def targets(self, attacker):
        if attacker in self.groups.engagements():
            return {}
        window = self.view.movement_window()
        spotting = NavalSpotting(self.view)
        targets = self.transit.targets(attacker)
        for target, group in list(targets.items()):
            actual_spotters = {row["spotter"] for row in spotting.attempts()
                               if row["window"] == window and row["target"] == target and row["spotted"]}
            if (actual_spotters and attacker not in actual_spotters or "Convoy" in group["kind"]
                    or self.transit.dispersal(attacker, target)):
                del targets[target]
                continue
            try:
                self.transit.ship_ratings(group)
            except ValueError:
                del targets[target]
        return targets

    def counterspot(self, attacker, defender):
        return attacker in NavalSpotting(self.view).spotted_groups(self.groups.group_side(defender))

    def protected_convoys(self, attacker, defender):
        enemy = self.groups.group_side(defender)
        states = self.groups.states()
        if not defender or not states.get(defender) or "Task Force" not in states[defender]["kind"]:
            return {}
        return {gid: state for gid, state in self.transit.targets(attacker).items()
                if self.groups.group_side(gid) == enemy and "Convoy" in state["kind"]}

    def candidates(self, anchors, prior=None):
        states = self.groups.states()
        sides = prior["sides"] if prior else [self.groups.group_side(anchor) for anchor in anchors]
        busy = self.groups.engagements()
        before = states[prior["active"][0] if prior else anchors[0]]
        extended = self.transit.extended_searchers()
        already = set(prior["participants"] if prior else anchors)
        available = [{}, {}]
        for gid, state in states.items():
            side = self.groups.group_side(gid)
            if (gid in busy or gid in already or gid in extended or side not in sides or state["port"]
                    or not state["members"] or state["zone"].upper() != before["zone"].upper()
                    or state.get("cargo")
                    or self.groups.needs_emergency([self.view.units.get(uid) for uid in state["members"]])):
                continue
            try:
                self.transit.ship_ratings(state)
            except ValueError:
                continue
            available[sides.index(side)][gid] = state
        if not prior:
            available[0].clear()
            if not self.counterspot(*anchors):
                available[1].clear()
        return available

    def split(self, group, ships, *, name, ruling):
        view, window = self.view, self.groups.require_window()
        prior = self.current(group)
        if not prior or prior["window"] != window or not name.strip() or not ruling.strip():
            raise ValueError("Name the new division and review the split between rounds of the current battle.")
        eligible = damaged_split_ships(prior, group)
        if not ships or len(set(ships)) != len(ships) or set(ships) - set(eligible):
            raise ValueError("Select distinct ships damaged in the last round that can split off.")
        before = {group: self.groups.states()[group]}
        original = before[group]["members"]
        new = uuid4().hex
        selected = [uid for uid in original if uid in ships]
        manifests = {group: {"name": before[group]["name"], "members": [uid for uid in original if uid not in ships]},
                     new: {"name": name.strip(), "members": selected}}
        definitions = view.load_unit_definitions_lookup()
        ratings = {}
        for uid in original:
            unit = view.units[uid]
            definition = definitions.get(unit["type_id"], {})
            face = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            if definition.get("review_status") != "Verified" or not face.get("ship_type"):
                raise ValueError("Use verified printed ship ratings when splitting an active division.")
            ratings[uid] = {"code": face["ship_type"].strip().upper(), "speed": str(to_fraction(face.get("tactical_speed")))}
        after = reorganized_groups(before, manifests, ratings, individual=True, cargo_destinations={})
        changes = [{"unit_id": uid, "before": view.units[uid], "after": {**view.units[uid], "naval_task_group": new}}
                   for uid in selected]
        self.groups.record_group_change(
            DIVISION_SPLIT, window, self.groups.group_side(group), before, after, changes, ruling,
            f"{name.strip()} split off after round {prior['round']}", primary=group, division=new, ratings=ratings,
            cargo_destinations={}, engagement=prior["engagement"], round=prior["round"])
        return new

    def resolve(self, attacker, defender, *, joins=None, orders=None, gunnery=None, torpedo_orders=None,
                ruling, manual_faces=None, weather=None, sea=None, opening_range="Long", maneuver_navies=None,
                night_order=None, full_secondary=False, protected_convoy=None, convoy_radar=False, augmented_screen=False,
                floatplane_ships=None):
        view, window = self.view, self.groups.require_window()
        anchors = [attacker, defender]
        prior = next((row for row in self.groups.engagements().values() if row.get("anchors") == anchors), None)
        if (not ruling.strip() or any(type(flag) is not bool for flag in (convoy_radar, full_secondary, augmented_screen))
                or prior and prior["window"] != window):
            raise ValueError("Review the active divisional engagement during its owning naval segment.")
        if not prior and (defender not in self.targets(attacker)
                          or self.transit.extended_searchers().intersection(anchors)):
            raise ValueError("Select the group that spotted an eligible opponent. Resolve Extended Search openings in Transit Combat.")
        if protected_convoy is not None:
            history = view.action_history
            pending = convoy_screens(history["entries"][:history["cursor"]], window)
            if (prior or protected_convoy not in self.protected_convoys(attacker, defender)
                    or any(row["anchors"][0] == attacker and row["scattering"]["convoy"] == protected_convoy
                           for row in pending.values())):
                raise ValueError("Choose an unengaged spotted convoy and its separately detached screen.")
        joins = joins if joins is not None else [[], []]
        available = self.candidates(anchors, prior)
        if (not isinstance(joins, list) or len(joins) != 2 or any(not isinstance(group, list) for group in joins)
                or any(gid not in available[i] for i in (0, 1) for gid in joins[i])):
            raise ValueError("Select eligible friendly reinforcements in the same sea zone.")
        lineup = ([[uid for uid in side if uid in prior["active"]] for side in prior["lineup"]]
                  if prior else [[attacker], [defender]])
        lineup = [base + extra for base, extra in zip(lineup, joins)]
        states = self.groups.states()
        before = {gid: states[gid] for side in lineup for gid in side}
        ratings = {gid: self.transit.ship_ratings(group) for gid, group in before.items()}
        winter = [gid for gid in lineup[1] if before[gid]["zone"].upper() in naval_ice_state(view)[0]]
        for gid in winter:
            for ship in ratings[gid].values():
                ship["speed"] = str(max(1, to_fraction(ship["speed"]) - 2))
        dice, rolls = iter(manual_faces) if manual_faces is not None else None, []

        def roll(purpose):
            face = None if dice is None else [next(dice, None)]
            die = view.dice_service.roll("1D10", purpose=purpose, manual_faces=face)
            rolls.append(die)
            return die

        date = [view.turn_state[key] for key in ("year", "month", "half")]
        if prior:
            conditions, night = prior["conditions"], prior["night"]
            zone = prior["weather_zone"]
            sea = conditions["sea"]
            opening = prior["opening"]
            full_secondary = prior["full_secondary"]
            night_order = prior["night_order"]
        else:
            zone = self.transit.weather_zone(tuple(states[attacker]["site"]))
            conditions = self.transit.recorded_conditions(attacker)
            conditions = {"weather": conditions.get("weather") or weather, "sea": conditions.get("sea") or sea}
            sea = conditions["sea"]
            opening = transit_weather_effects(conditions["weather"], sea)[0] or opening_range
            if opening not in ("Long", "Short"):
                raise ValueError("Review the opening range when weather is unavailable.")
            if night_order is None and polar_night_check(date[1], zone):
                night_order = {"requested": False, "capabilities": [self.transit.night_capability(states[gid]) for gid in anchors],
                               "polar_modifier": 0, "choice": "Long"}
            night = night_opening(night_order, date[1], zone, opening, roll) if night_order else None
        number = prior["round"] + 1 if prior else 1
        counterspot = prior["counterspot"] if prior else self.counterspot(*anchors)
        counters = {uid: view.units[uid] for manifest in ratings.values() for uid in manifest}
        definitions = view.load_unit_definitions_lookup()
        scattering = None
        if prior and prior["scattering"]:
            scattering = {**prior["scattering"], "prior_rounds": prior["screened_rounds"]}
        elif protected_convoy is not None:
            profiles = {uid: {**self.transit.fire_profile(uid, None, definitions), "protection": ship["protection"]}
                        for uid, ship in ratings[attacker].items() if ship["ammo"] < MAGAZINE_CHARGES}
            exempt = convoy_radar or self.transit.night_capability(states[attacker]) == "NNCT"
            scattering = {"convoy": protected_convoy, "prior_rounds": 0, "profiles": profiles,
                          "gunnery": str(sum(scatter_gunnery(profiles).values())), "exempt": exempt}
        bands = divisions_for_round(
            before, lineup, anchors, number, prior, joins, "Short" if scattering else night["range"] if night else opening,
            counterspot)
        guns = {uid: self.transit.fire_profile(uid, None, definitions) for uid in {
            order.get("source") for order in gunnery or ()} if uid in counters}
        famine = soviet_food_effects(view).famine
        efficiencies = list(maneuver_efficiencies(date[0], maneuver_navies, soviet_famine=famine))
        participants = list(dict.fromkeys([*(prior["participants"] if prior else ()), *before]))
        row = {"engagement": prior["engagement"] if prior else uuid4().hex, "anchors": anchors, "window": window,
               "sides": prior["sides"] if prior else [self.groups.group_side(gid) for gid in anchors],
               "lineup": lineup, "joins": joins, "participants": participants, "round": number, "bands": bands,
               "opening": opening, "conditions": conditions, "sea": sea, "date": date, "weather_zone": zone,
               "night_order": night_order, "night": night, "winter": winter, "efficiencies": efficiencies,
               "maneuver_navies": maneuver_navies, "soviet_famine": famine, "counterspot": counterspot,
               "full_secondary": full_secondary, "augmented_screen": augmented_screen,
               "before_groups": before, "ratings": ratings, "guns": guns,
               "counters": counters, "orders": orders or {}, "gunnery": gunnery or [], "scattering": scattering,
               "torpedo_orders": torpedo_orders or [], "prior_fired": prior["fired"] if prior else [],
               "prior_screens": prior["screens"] if prior else {}, "ruling": ruling.strip()}
        if prior and prior.get("escort_links"):
            row["escort_links"] = prior["escort_links"]
        if sea in ("Rough", "Stormy"):
            row["gunnery_sea"] = sea
        if sea == "Stormy" and torpedo_orders:
            row["torpedo_sea"] = sea
        prior_spotters = (prior or {}).get("floatplane_paid", [])
        if floatplane_ships or prior_spotters:
            row.update(floatplane_ships=[] if floatplane_ships is None else floatplane_ships,
                       prior_floatplanes=prior_spotters)
        row.update(run_division_round(row, roll), rolls=rolls)
        if dice is not None and next(dice, None) is not None:
            raise ValueError("Supply one die digit per actual roll.")
        activity, fresh = activity_ships(DIVISION_ROUND, row)
        maintenance = SovietNavalMaintenance(view)
        maintenance.require_assigned(activity)
        maintenance.ledger.activity(activity, window[0], fresh)
        changes = row["counter_changes"]
        pictures = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                    for change in changes if change["after"]}
        append_event(view.action_history, DIVISION_ROUND, row, f"Divisional transit · round {number} · {row['status']}")
        view.apply_combat_counter_snapshots(changes, "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
