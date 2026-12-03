"""Reviewed Soviet frontline air restrictions, R16a 17.C.10.h.i.2 and 8.b."""

from game.action_history import append_event
from game.soviet_opening import guided_invasion_turn
from maps.hex_model import projected_hex_distance
from rules.dice import validate_roll
from rules.sides import nationality_key
from rules.soviet_politics import OPENING_AIR_REVIEW
from rules.soviet_special_units import SOVIET_NAMES


def soviet_plane(view, definition):
    return (definition.get("counter_category") == "Air unit" and definition.get("review_status") == "Verified"
            and nationality_key(definition.get("nationality") or "") in SOVIET_NAMES
            and view.campaign_unit_side(definition) == "allied")


class SovietOpeningAir:
    def __init__(self, view):
        self.view = view
        self.turn = guided_invasion_turn(view)
        self.front, self.rolls = {}, {}
        if self.turn != 1:
            return
        history = view.action_history
        for entry in history["entries"][:history["cursor"]]:
            if entry["kind"] != OPENING_AIR_REVIEW:
                continue
            row = entry["payload"]
            if row["operation"] == "front":
                self.front[tuple(row["site"])] = row["distance"]
            elif row["window"][:2] == view.movement_window()[:2]:
                self.rolls[row["unit_id"]] = row

    def soviet_base(self, site):
        view = self.view
        return (view.hexes.get(site, {}).get("owner_side") == "allied" and
                (nationality_key(view.starting_nationality(site) or "") in SOVIET_NAMES or any(self.based_roster(site))))

    def based_roster(self, site):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        return [
            soviet_plane(view, definitions.get(unit["type_id"], {})) for unit in view.units.values()
            if unit["hex_key"] == site and (unit.get("air_base") or {}).get("kind") == "airbase"
            and not unit.get("mission")
        ]

    def frontline(self, site):
        if site not in self.front:
            raise ValueError("Review this Soviet airbase's nearest frontline hex in Soviet Political Orders.")
        return self.front[site] <= 50

    def check_mission(self, unit, definition, kind):
        if self.turn != 1 or kind == "transfer" or not soviet_plane(self.view, definition):
            return
        if self.frontline(unit["hex_key"]) and kind not in ("bombing",):
            raise ValueError("June II frontline Soviet aircraft may transfer, bomb without escorts, or attempt local interception.")

    def intercept_limit(self, unit, definition, normal):
        if not self.turn or not soviet_plane(self.view, definition):
            return normal
        if self.turn in (2, 3):
            return min(1, normal)
        if unit["hex_key"] not in self.front:
            return None
        if not self.frontline(unit["hex_key"]):
            return normal
        row = self.rolls.get(unit["unit_id"])
        return 0 if row and tuple(row["site"]) == unit["hex_key"] and row["roll"]["value"] + row["modifier"] > 6 else None

    def front_review(self, site, front, *, ruling):
        view = self.view
        if self.turn != 1 or view.history_blocked() or not ruling.strip() or not self.soviet_base(site):
            raise ValueError("Select a Soviet airbase and review the nearest Axis frontline hex during June II 1941.")
        if front not in view.enemy_ground_hexes("allied", view.load_unit_definitions_lookup()) and (
            view.hexes.get(front, {}).get("owner_side") != "axis" or not any(
                view.hexes.get(key, {}).get("owner_side") == "allied" for key, _ in view.movement_neighbors(front, {})
            )
        ):
            raise ValueError("Choose a verified Axis force or an Axis-held hex on the reviewed frontline.")
        grid, x, y = view.hex_key_geometry(site)
        _, fx, fy = view.hex_key_geometry(front)
        distance = projected_hex_distance(grid, (x, y), (fx, fy))
        if distance is None:
            raise ValueError("The frontline distance crosses an unresolved map join.")
        row = {"operation": "front", "site": list(site), "front": list(front), "distance": distance,
               "window": view.movement_window(), "ruling": ruling.strip()}
        return self.commit(row, f"Soviet opening airbase · frontline distance {distance} hexes")

    def interception_review(self, uid, *, ruling, modifier=0, manual_faces=None):
        view = self.view
        unit = view.units.get(uid, {})
        definition = view.load_unit_definitions_lookup().get(unit.get("type_id"), {})
        site = unit.get("hex_key")
        from rules.air_defense import day_interception_range
        if (self.turn != 1 or view.history_blocked() or not ruling.strip() or type(modifier) is not int or uid in self.rolls
                or not site or not soviet_plane(view, definition) or not self.frontline(site)
                or day_interception_range(definition, view.effective_unit_face(unit)) is None
                or tuple((unit.get("air_base") or {}).get("hex_key") or ()) != site):
            raise ValueError("Select a Soviet frontline day fighter without a June II interception check in this Player Turn.")
        roll = validate_roll(view.dice_service.roll("1D10", purpose="Soviet opening interception", manual_faces=manual_faces))
        row = {"operation": "interception", "unit_id": uid, "site": list(site), "modifier": modifier, "roll": roll,
               "window": view.movement_window(), "ruling": ruling.strip()}
        outcome = "may intercept over base" if roll["value"] + modifier > 6 else "interception denied"
        return self.commit(row, f"{unit['name']} · D10 {roll['value']} · {outcome}")

    def commit(self, row, description):
        append_event(self.view.action_history, OPENING_AIR_REVIEW, row, description)
        self.view.history_changed.emit()
        self.view.stack_changed.emit()
        return row
