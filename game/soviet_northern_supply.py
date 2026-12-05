"""Campaign reviews for the Soviet northern supply exceptions."""

from game.action_history import append_event
from rules.foundations import to_fraction
from rules.national_operations import LENINGRAD_CORE
from rules.positional_aa import is_positional_aa
from rules.sides import nationality_key
from rules.soviet_northern_supply import (
    KRONSHTADT, LADOGA_ENGINEER, ORANIENBAUM, ORANIENBAUM_SUPPLY, ROAD_OF_LIFE_REVIEW, ROAD_OF_LIFE_SITES,
    VOLKHOV, road_of_life_leg, road_of_life_needs_engineers, road_of_life_track_sites,
)
from rules.supply import assess_supply_marker
from rules.turn_sequence import phasing_side, unit_stacking_points


class SovietNorthernSupply:
    def __init__(self, view):
        self.view = view

    def entries(self):
        history = self.view.action_history
        return history["entries"][:history["cursor"]]

    def require_initial_phase(self):
        view = self.view
        window = view.movement_window()
        if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
                or phasing_side(view.turn_state) != "allied" or window[2] != "initial_supply_and_events"):
            raise ValueError("Review northern Soviet supply during the Allied Initial Phase supply substep.")
        return window[:2]

    def soviet_ground(self):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        for uid, unit in view.units.items():
            definition = definitions.get(unit["type_id"], {})
            if (definition.get("review_status") == "Verified" and definition.get("counter_category") == "Ground unit"
                    and nationality_key(definition.get("nationality") or "") in ("soviet union", "ussr")
                    and view.campaign_unit_side(definition) == "allied"):
                yield uid, unit, definition

    def held_by_soviets(self, sites):
        view = self.view
        enemies = view.enemy_ground_hexes("allied", view.load_unit_definitions_lookup())
        return all(view.hexes.get(site, {}).get("owner_side") == "allied"
                   and nationality_key(view.starting_nationality(site) or "") in ("soviet union", "ussr")
                   and site not in enemies for site in sites)

    def oranienbaum_candidates(self):
        return {uid: (unit, definition) for uid, unit, definition in self.soviet_ground()
                if unit["hex_key"] == ORANIENBAUM and self.view.ground_supply_status(unit) != "Offensive"}

    def leningrad_expenditures(self, window):
        return {tuple(row["hex_key"])
                for entry in self.entries() if entry["kind"] == "supply_logistics"
                if (row := entry["payload"])["operation"] == "gsp_general" and row["side"] == "allied"
                and row["nation"] == "soviet union" and row["player_turn"] == window
                and tuple(row["hex_key"]) in LENINGRAD_CORE}

    def supply_oranienbaum(self, unit_ids, *, status, confirmed, ruling):
        window, view = self.require_initial_phase(), self.view
        if (status not in ("General", "E1") or confirmed is not True or not ruling.strip()
                or not self.held_by_soviets(LENINGRAD_CORE | {ORANIENBAUM, KRONSHTADT})):
            raise ValueError("Confirm current Leningrad LOC evidence and Soviet control of Oranienbaum, Kronshtadt, and Leningrad.")
        expenditures = self.leningrad_expenditures(window) if status == "E1" else ()
        if status == "E1" and not expenditures:
            raise ValueError("Record Soviet General Supply spending in Leningrad this Initial Phase before assigning barge E1.")
        candidates = self.oranienbaum_candidates()
        if not unit_ids or len(set(unit_ids)) != len(unit_ids) or any(uid not in candidates for uid in unit_ids):
            raise ValueError("Select distinct verified Soviet ground counters in Oranienbaum.")
        if status == "E1" and any(view.ground_supply_status(candidates[uid][0]) == "General" for uid in unit_ids):
            raise ValueError("Exclude counters that already have General Supply this Initial Phase.")
        changes, points = [], {}
        for uid in unit_ids:
            before, definition = candidates[uid]
            face = view.effective_unit_face(before)
            if is_positional_aa(definition, face):
                # R16a 17.C.10.d.vi includes positional AA in the barge
                # allowance, so use its transport size under 5.A.3.g.
                size = unit_stacking_points(definition, active_face=face, for_transport=True, unit=before)
                if size["status"] != "allowed":
                    raise ValueError(size["explanation"])
                sp = size["value"]
            else:
                sp = view.combat_stacking_points(definition, face, before["name"])
            after = view._ground_supply_assessment(before, status)
            if status == "E1":
                after["supply_marker"] = assess_supply_marker(None, "Overextended", view.turn_state)
            changes.append({"unit_id": uid, "before": before, "after": after})
            points[uid] = str(sp)
        row = {"player_turn": window, "status": status, "points": points, "counter_changes": changes,
               "spent_at": list(min(expenditures)) if expenditures else None, "ruling": ruling.strip()}
        append_event(view.action_history, ORANIENBAUM_SUPPLY, row,
                     f"Oranienbaum barge supply · {status} for {sum(map(to_fraction, points.values()))} SP")
        view.units.update((change["unit_id"], change["after"]) for change in changes)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row

    def road_quartermasters(self):
        for uid, unit, definition in self.soviet_ground():
            name = " ".join((definition.get("designation") or "").upper().split()).replace("LF ", "LF")
            if definition.get("unit_type") != "Quarter Master" or name.split()[-1:] not in (["LF1"], ["LF2"]):
                continue
            face = self.view.effective_unit_face(unit)
            rating = (definition.get("ground") or {}).get(face, {}).get("printed_rating")
            if unit["hex_key"] in ROAD_OF_LIFE_SITES and str(rating).strip().upper() == "OP":
                yield uid, unit, name.split()[-1]

    def swamp_engineers(self):
        eligible = {LADOGA_ENGINEER: [], VOLKHOV: []}
        for uid, unit, definition in self.soviet_ground():
            site = unit["hex_key"]
            if site not in eligible or unit.get("entrained"):
                continue
            face = self.view.effective_unit_face(unit)
            kind = ((definition.get("ground") or {}).get(face, {}).get("unit_type_override")
                    or definition.get("unit_type") or "")
            if kind.endswith(" Engineer") or kind == "Engineer":
                eligible[site].append(uid)
        if not all(eligible.values()):
            raise ValueError("Unfrozen Poor or Severe weather requires a Soviet engineer at PG:2626 and another at Volkhov.")
        return [min(ids) for ids in eligible.values()]

    def review_road_of_life(self, uid, destination, *, points, sp, confirmed, ruling):
        window, view = self.require_initial_phase(), self.view
        candidates = {key: (unit, qm) for key, unit, qm in self.road_quartermasters()}
        if uid not in candidates or confirmed is not True or not ruling.strip() or not self.held_by_soviets(LENINGRAD_CORE):
            raise ValueError("Choose an emplaced LF1 or LF2 and confirm Leningrad is held but cut off from ordinary supply.")
        unit, qm = candidates[uid]
        path = road_of_life_leg(unit["hex_key"], destination)
        if not path or not self.held_by_soviets(path):
            raise ValueError("Use a continuous Soviet-held land leg on one printed Road of Life branch.")
        track_weather = {}
        for site in sorted(road_of_life_track_sites(path)):
            conditions = view.evaluate_hex_weather(site).get("value") or {}
            track_weather[site] = conditions.get("weather"), conditions.get("frozen_tier")
        engineers = self.swamp_engineers() if road_of_life_needs_engineers(path, track_weather) else []
        row = {"player_turn": window, "side": "allied", "unit_id": uid, "qm": qm, "path": [list(site) for site in path],
               "points": str(points), "sp": str(sp), "engineers": engineers, "ruling": ruling.strip(),
               "track_weather": [[list(site), *conditions] for site, conditions in track_weather.items()]}
        append_event(view.action_history, ROAD_OF_LIFE_REVIEW, row,
                     f"Road of Life · {qm} · {sp} SP reviewed on {len(path) - 1} land crossings")
        view.history_changed.emit()
        return row
