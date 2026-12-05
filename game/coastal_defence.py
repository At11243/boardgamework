"""Resolve a reviewed coastal battery response to a recorded naval gunfire mission."""
from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.coastal_supply import CoastalSupply, coastal_profile
from game.naval_spotting import NavalSpotting
from game.naval_routes import naval_weather
from game.naval_task_groups import NavalTaskGroups
from rules.coastal_defence import (
    coastal_fire_result, coastal_range_exception, coastal_rounds, coastal_target_drms, coastal_torpedo_result,
    validate_coastal_torpedo_orders,
)
from rules.foundations import to_fraction
from rules.fortification_state import FortificationLedger
from rules.naval_combat import HIT_POINTS, fall_of_shot_fuel
from rules.naval_gunfire import gunfire_targets, recorded_bombardments
from rules.rail import RailState


class CoastalDefence:
    def __init__(self, view):
        self.view = view
        self.groups = NavalTaskGroups(view)
        self.supply = CoastalSupply(view)

    def mission(self, group):
        history = self.view.action_history
        return next((entry for entry in reversed(history["entries"][:history["cursor"]])
                     if entry["kind"] == "naval_gunfire" and entry["payload"]["group_id"] == group
                     and entry["payload"]["window"] == self.view.movement_window()), None)

    def transit(self, group):
        view = self.view
        history = view.action_history
        for entry in reversed(history["entries"][:history["cursor"]]):
            if entry["kind"] not in ("naval_task_group", "naval_gunfire"):
                continue
            row = entry["payload"]
            if row["group_id"] != group:
                continue
            if (entry["kind"] != "naval_task_group" or row["window"] != view.movement_window()
                    or not row["before_group"] or row.get("hold")):
                break
            enemy = "allied" if row["side"] == "axis" else "axis"
            if group in NavalSpotting(view).spotted_groups(enemy):
                return entry
            break
        return None

    def batteries(self, mission):
        if mission is None:
            return {}
        view = self.view
        enemy = "allied" if mission["payload"]["side"] == "axis" else "axis"
        definitions = view.load_unit_definitions_lookup()
        ledger = self.supply.ledger()
        entries = self.supply.entries()
        battery_bombardment = any(attack["target"] == "coastal_battery"
                                  for attack in recorded_bombardments(mission["payload"]))
        damage = FortificationLedger(entries, simultaneous_mission=mission["action_id"] if battery_bombardment else None)
        turns = RailState(entries, view.turn_state).turn_starts
        valid = {}
        for uid, unit in view.units.items():
            definition = definitions.get(unit["type_id"], {})
            if view.campaign_unit_side(definition, unit) != enemy or ledger.state(uid)[0] == "Depleted" or uid in damage.destroyed:
                continue
            if ratings := coastal_profile(view, unit, definition):
                try:
                    level, long = to_fraction(ratings["cd_level"]), to_fraction(ratings.get("cd_long") or "0")
                except ValueError:
                    continue
                if level.denominator != 1 or long.denominator != 1:
                    continue
                exception = coastal_range_exception(unit["type_id"], view.effective_unit_face(unit))
                if exception is not None:
                    level, long = exception.short, exception.long
                naval, reach, torpedoes = damage.naval_profile(uid, view.movement_window(), int(level), int(long), active_starts=turns)
                if exception is not None:
                    reach = min(reach, naval)
                indicator = ratings.get("torpedoes", "Unknown") if torpedoes else "Absent"
                if naval or indicator == "Present":
                    valid[uid] = unit, {**ratings, "cd_level": str(naval), "cd_long": str(reach), "torpedoes": indicator}
        return valid

    def conditions(self, group):
        state = self.groups.states().get(group)
        return naval_weather(self.view, tuple(state["site"]), zone=state.get("zone")) if state else {}

    def record(self, group, battery_id, *, weather, drm, critical_drm, ruling, manual_faces=None, transit=False,
               sea=None, waters=None, torpedo_orders=None, isolated=False):
        view, window = self.view, self.groups.require_window()
        mission = self.transit(group) if transit else self.mission(group)
        before = self.groups.states().get(group)
        candidate = self.batteries(mission).get(battery_id)
        supply, _ = self.supply.ledger().state(battery_id)
        if supply == "Depleted":
            raise ValueError("This battery is ammunition depleted. Resupply it before firing.")
        if type(isolated) is not bool:
            raise ValueError("Review whether the battery is isolated before firing.")
        if (not candidate or not before or (before.get("port") and not transit) or not before["members"]
                or before["site"] != mission["payload"]["after_group"]["site"]
                or group in self.groups.engagements() or not ruling.strip()):
            raise ValueError("Choose a reviewed opposing battery. Confirm range to the mission or adjacent restricted waters on the spotted sailing leg.")
        history = view.action_history
        if any(entry["kind"] == "coastal_fire" and entry["payload"]["mission_id"] == mission["action_id"]
               and entry["payload"]["battery_id"] == battery_id for entry in history["entries"][:history["cursor"]]):
            raise ValueError("This battery has already fired on this mission or sailing leg.")
        battery, profile = candidate
        level, long = (to_fraction(profile["cd_level"]), to_fraction(profile.get("cd_long") or "0"))
        if level.denominator != 1 or long.denominator != 1:
            raise ValueError("Review the printed whole-number coastal battery ratings.")
        level, long = int(level), int(long)
        exception = coastal_range_exception(battery["type_id"], view.effective_unit_face(battery))
        fire_context = None
        conditions = self.conditions(group)
        sea = conditions.get("sea_condition") or sea
        if waters is not None:
            weather = conditions.get("weather") or weather
            fire_context = {"sea": sea, "waters": waters}
        target_drms = coastal_target_drms(fire_context, before)
        coastal_rounds(level, long, weather, transit=transit, range_exception=exception)
        payload = mission["payload"]
        simultaneous = not transit and (battery["hex_key"] in gunfire_targets(payload) or payload.get("pre_spotted", False))
        definitions = view.load_unit_definitions_lookup()
        manifest = {}
        counters = {}
        for uid in before["members"]:
            unit = view.units[uid]
            definition = definitions.get(unit["type_id"], {})
            naval = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            if (definition.get("review_status") != "Verified" or not naval.get("ship_type")
                    or naval["ship_type"] in ("NSP", "LB", "LC") or unit["hex_key"] != tuple(before["site"])):
                raise ValueError("Use reviewed warship counters in an intact task group at its firing position.")
            protection = to_fraction(naval.get("protection"))
            if protection.denominator != 1 or not 1 <= protection <= len(HIT_POINTS):
                raise ValueError("Review every target vessel's protection.")
            manifest[uid] = {"protection": int(protection), "code": naval["ship_type"]}
            counters[uid] = unit
        indicator = profile.get("torpedoes", "Unknown")
        if not level and not torpedo_orders:
            raise ValueError("The damaged battery has no guns available. Allocate its surviving torpedoes.")
        if torpedo_orders is not None and torpedo_orders != []:
            validate_coastal_torpedo_orders(indicator, torpedo_orders, manifest, supply=supply, sea=sea)
        faces = iter(manual_faces) if manual_faces is not None else None

        def roll(purpose):
            return view.dice_service.roll("1D10", purpose=purpose, manual_faces=[next(faces, None)] if faces is not None else None)

        shots, surviving = coastal_fire_result(level, long, weather, drm, critical_drm, manifest, counters, roll,
                                                transit=transit, target_drms=target_drms, supply=supply, range_exception=exception,
                                                stormy=sea == "Stormy")
        torpedo_shots = []
        if torpedo_orders:
            torpedo_shots, surviving = coastal_torpedo_result(torpedo_orders, manifest, surviving, roll)
        if faces is not None and next(faces, None) is not None:
            raise ValueError("Supply one die digit per actual coastal-fire roll.")
        changes = [{"unit_id": uid, "before": unit, "after": surviving[uid]}
                   for uid, unit in counters.items() if surviving[uid] != unit]
        after = {**before, "members": [uid for uid in before["members"] if surviving[uid] is not None]}
        if after["members"] != before["members"]:
            after = fall_of_shot_fuel(before, after, 0, ())
        row = {"window": window, "group_id": group, "side": payload["side"], "mission_id": mission["action_id"],
               "battery_id": battery_id, "site": list(battery["hex_key"]), "simultaneous": simultaneous,
               "before_group": before, "after_group": after, "level": level, "long_range": long,
               "weather": weather, "drm": drm, "critical_drm": critical_drm, "manifest": manifest,
               "targets": counters, "shots": shots, "ruling": ruling.strip(), "counter_changes": changes,
               "transit": transit, "individual_fuel": True, "supply": {"status": supply, "isolated": isolated}}
        if exception is not None:
            row["ob_battery"] = battery["type_id"]
        if fire_context is not None:
            row["fire_context"] = fire_context
        if sea == "Stormy":
            row["gunnery_sea"] = sea
        if torpedo_orders:
            row["torpedoes"] = {"indicator": indicator, "orders": torpedo_orders, "shots": torpedo_shots}
            if sea == "Stormy":
                row["torpedoes"]["sea"] = sea
        pictures = {item["unit_id"]: face_pixmap(item["after"], view.counter_project_dir) for item in changes if item["after"]}
        timing = "restricted-water transit fire" if transit else (
            "simultaneous fire" if simultaneous else "fire after naval gunfire"
        )
        append_event(view.action_history, "coastal_fire", row, f"{battery['name']} · {timing}")
        view.apply_combat_counter_snapshots(changes, "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
