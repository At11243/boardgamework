"""Western Allied carpet bombing under R16a 8.H.7.e, printed p55 / PDF p57."""
from dataclasses import replace
from fractions import Fraction

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.airbase_strike import AirbaseStrike
from game.combat_sequence import attack_for, authorize_air_result, orders, record_order
from game.strategic_strike import WESTERN_HEAVIES, recorded_flying_weather
from rules.air_operations import aircraft_wing_size
from rules.combat_sequence import CARPET, CARPET_REVIEW, SUPPORT, carpet_factors, carpet_incidents, carpet_strength, validate_carpet_review
from rules.foundations import floor_whole, to_fraction
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side


class CarpetBombing(AirbaseStrike):
    opening_airbase_attack = False

    def available(self):
        return self.view.movement_window()[2] == SUPPORT and not self.view.history_blocked()

    def operational(self, unit, definition, ratings):
        return to_fraction(ratings.get("strategic_bombing"))

    def rating(self, uid, target):
        unit, side, definition, face = self.ready_aircraft(uid)
        data = definition["aircraft"][face]
        code = (data.get("aircraft_type_code") or "").strip().upper()
        if (side != "allied" or code != "HB"
                or nationality_key(definition.get("nationality") or "") not in WESTERN_HEAVIES):
            raise ValueError("Carpet bombing requires Western Allied Type HB aircraft.")
        return unit, side, {**self.bombing_load(unit, target, definition, face), "bomber_group": "western_hb"}

    def require_wings(self, units):
        pending, suspended = carpet_status(self.view)
        if suspended or any(row["window"][:2] < self.view.movement_window()[:2] for row in pending.values()):
            raise ValueError("Carpet bombing requires an active policy and all prior Allied Initial Phase reviews.")
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        wings = sum(aircraft_wing_size(definitions[unit["type_id"]], view.effective_unit_face(unit)) for unit in units)
        if wings < 25:
            raise ValueError("Commit at least 25 wing equivalents of Western Allied Type HB aircraft.")
        return wings

    def roll_short(self, mission_id, *, trigger_faces=None, loss_faces=None):
        view = self.view
        state = orders(view)
        mission = state.require_resolution(mission_id, state.phasing)
        if mission["mission_kind"] != "carpet" or mission_id in state.short_bombing:
            raise ValueError("Check short bombing only once for each carpet mission.")
        trigger = view.dice_service.roll("1D10", purpose="Carpet bombing short bombing", manual_faces=trigger_faces)
        loss = (view.dice_service.roll("1D10", purpose="Short bombing attacking CF losses", manual_faces=loss_faces)
                if trigger["value"] >= 9 else None)
        return record_order(view, "short_roll", state.phasing, mission=mission_id, trigger=trigger, loss=loss)

    def casualty_options(self, attack):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        result = []
        for option in view.combat_casualty_options([uid for uid in attack["attacker_ids"] if uid in view.units], definitions):
            unit = view.units[option.unit_id]
            definition = definitions[unit["type_id"]]
            face = view.effective_unit_face(unit)
            data = definition.get("ground", {}).get(face, {})
            strength = to_fraction(data.get("attack") or data.get("combat_strength"))
            if strength <= 0:
                continue
            reduced = None
            if option.reduction_loss is not None:
                other = definition.get("ground", {}).get("back" if face == "front" else "front", {})
                drop = strength - to_fraction(other.get("attack") or other.get("combat_strength"))
                if 0 < drop < strength:
                    reduced = drop
            result.append(replace(option, full_loss=strength, reduction_loss=reduced))
        return result

    def record(self, mission_id, casualties, *, axis_cev, defense_faces=None, rounding_faces=None):
        view = self.view
        state = orders(view)
        order = state.require_resolution(mission_id, state.phasing)
        cev = to_fraction(axis_cev)
        if cev < Fraction(1, 2):
            raise ValueError("Enter the reviewed Axis CEV before carpet bombing, at least 0.5.")
        attack_id, side, committed, plan = (order[field] for field in ("attack_id", "side", "loads", "defense"))
        timing = authorize_air_result(view, mission_id, attack_id, side, committed, plan, "1", kind="carpet")
        attack = attack_for(view, attack_id)
        target = tuple(attack["target_hex"])
        if state.phasing != "allied":
            raise ValueError("Carpet bombing supports a Western Allied ground attack.")
        if mission_id not in state.short_bombing:
            raise ValueError("Record the short bombing check before resolving the mission.")
        weather = recorded_flying_weather(view, target)
        if weather is None:
            raise ValueError("Determine the target weather before resolving carpet bombing (R16a 8.H.1.a).")
        wings = self.require_wings([self.rating(uid, target)[0] for uid in committed])
        short = state.short_bombing[mission_id]
        ground, pictures = [], {}
        if short["loss"]:
            options = self.casualty_options(attack)
            required = min(short["loss"]["value"], sum(item.full_loss for item in options))
            ground, pictures = view.prepare_combat_casualties(required, options, casualties)
            for change in ground:
                change["cf"] = change.pop("sp")
        elif casualties:
            raise ValueError("The short bombing check caused no friendly losses.")
        loads, defended, changes, _ = self.resolve_flight(target, side, committed, plan, defense_faces,
                                                          mission_kind="strategic_bombing", defense_label="Carpet bombing")
        total = carpet_strength(loads, weather)
        roll = (view.dice_service.roll("1D10", purpose="Carpet bombing fractional strength", manual_faces=rounding_faces)
                if total != floor_whole(total) else None)
        factors = carpet_factors(loads, roll["value"] if roll else None, weather=weather)
        air = list(changes.values())
        pictures.update({item["unit_id"]: face_pixmap(item["after"], view.counter_project_dir) for item in air if item["after"]})
        row = {"window": view.movement_window(), "attack_id": attack_id, "site": list(target), "side": side,
               "loads": loads, "defense": defended, "wings": str(wings), "roll": roll, "factors": factors, "weather": weather,
               "short": short, "axis_cev": str(cev), "friendly_losses": ground, "counter_changes": air + ground,
               "ruling": order["ruling"], **timing}
        append_event(view.action_history, CARPET, row, f"Carpet bombing · {factors} combat factors")
        view.apply_combat_counter_snapshots(row["counter_changes"], "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row


def carpet_status(view):
    history = view.action_history
    return carpet_incidents(history["entries"][:history["cursor"]])


def carpet_review_due(view):
    return bool(phasing_side(view.turn_state) == "allied" and view.movement_window()[2] == "initial_air_and_naval_coop"
                and carpet_status(view)[0])


def record_carpet_review(view, incidents, ruling, *, manual_faces=None):
    if not carpet_review_due(view) or view.history_blocked():
        raise ValueError("Review prior short bombing during the next Allied Initial Phase Air Pool Balancing.")
    pending, _ = carpet_status(view)
    if set(incidents) != set(pending) or any(value not in (2, 5) for value in incidents.values()) or not ruling.strip():
        raise ValueError("Record the reviewed same or other contingent for each short bombing incident.")
    roll = view.dice_service.roll("percentile", purpose="Continuation of carpet bombing after short bombing", manual_faces=manual_faces)
    row = validate_carpet_review({"window": view.movement_window(), "side": "allied", "incidents": incidents,
                                  "ruling": ruling.strip(), "roll": roll})
    append_event(view.action_history, CARPET_REVIEW, row, "Carpet bombing suspended" if row["suspended"] else "Carpet bombing may continue")
    view.history_changed.emit()
    return row
