"""Resolve scattering against a spotted NSP convoy and save its affected manifests."""
from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.naval_cargo import NavalCargo, reduced_embarked_unit
from game.naval_transit import NavalTransit
from game.naval_routes import naval_weather
from game.soviet_naval_maintenance import SovietNavalMaintenance
from rules.convoy_scatter import escort_evasion, scatter_gunnery, scatter_losses, scatter_manifest, scattering_light
from rules.foundations import to_fraction
from rules.naval_cargo import embarked_points
from rules.naval_divisions import convoy_screens
from rules.naval_service import MAGAZINE_CHARGES
from rules.soviet_naval_maintenance import activity_ships


class ConvoyScatter(NavalTransit):
    def screened(self, attacker, defender=None):
        history = self.view.action_history
        return {row["scattering"]["convoy"]: row
                for row in convoy_screens(history["entries"][:history["cursor"]], self.view.movement_window()).values()
                if row["anchors"][0] == attacker and (defender is None or row["scattering"]["convoy"] == defender)}

    def targets(self, attacker):
        if attacker in self.groups.engagements():
            return {}
        available = {uid: group for uid, group in super().targets(attacker).items() if "Convoy" in group["kind"]}
        states = self.groups.states()
        available.update({gid: states[gid] for gid in self.screened(attacker) if gid in states and states[gid]["members"]})
        return available

    def resolve(self, attacker, defender, *, gunnery, rounds, evaded, night, radar, ruling,
                escort_evasion_modifier=None, lighting_order=None):
        view, window = self.view, self.groups.require_window()
        target = self.targets(attacker).get(defender)
        if not target or not ruling.strip():
            raise ValueError("Choose a spotted enemy convoy and record the gunnery and escort evidence.")
        source = self.groups.states()[attacker]
        screen = self.screened(attacker, defender).get(defender)
        if screen:
            if screen["status"] != "resolved":
                raise ValueError("Finish the convoy's screen battle before allocating scattering losses.")
            gunnery, rounds = screen["scattering"]["gunnery"], screen["screened_rounds"]
            evaded, night, radar = False, bool((screen["night"] or {}).get("active")), screen["scattering"]["exempt"]
            escort_evasion_modifier = lighting_order = None
        shots = self.ship_ratings(source) if not screen else {}
        armed = [uid for uid, ship in shots.items() if ship["ammo"] < MAGAZINE_CHARGES]
        gun_profiles = None
        if gunnery is None:
            definitions = view.load_unit_definitions_lookup()
            gun_profiles = {uid: {**self.fire_profile(uid, defender, definitions),
                                  "protection": shots[uid]["protection"]} for uid in armed}
            factors = scatter_gunnery(gun_profiles)
            gunnery = sum(factors.values())
            armed = [uid for uid in armed if factors[uid] > 0]
        if to_fraction(gunnery) > 0 and not armed and not screen:
            raise ValueError("The attacking force has no combat ammunition.")
        if not screen and rounds > source["fuel"]:
            raise ValueError("The attacking force lacks fuel for those screening rounds.")
        lift = NavalCargo(view).shipping_lift(target)
        if not lift:
            raise ValueError("This convoy has no reviewed NSP shipping to scatter.")
        escort_ids = [uid for uid in target["members"] if uid not in lift]
        if evaded and not escort_ids:
            raise ValueError("Record a successful escort evasion only for an escorted convoy.")
        light = None
        if lighting_order is not None:
            if rounds and (not isinstance(lighting_order, dict) or lighting_order.get("mode") != "reviewed"):
                raise ValueError("Record the reviewed light conditions for screening rounds already fought.")
            light = scattering_light(lighting_order, view.turn_state["month"], self.weather_zone(tuple(source["site"])),
                                     lambda purpose: view.dice_service.roll("1D10", purpose=purpose))
            night, radar = light["active"], light["exempt"]
        evasion = None
        if escort_evasion_modifier is not None:
            if evaded or rounds or not escort_ids:
                raise ValueError("Roll opening evasion with an escorted convoy before recording any screening rounds.")
            escort_ratings = self.ship_ratings({**target, "members": escort_ids})
            speeds = [{uid: ship["speed"] for uid, ship in ratings.items()} for ratings in (shots, escort_ratings)]
            sea = naval_weather(view, tuple(target["site"]), zone=target.get("zone")).get("sea_condition")
            roll = view.dice_service.roll("1D10", purpose="Convoy escort evasion")
            result = escort_evasion(speeds, source, target, lift, sea, escort_evasion_modifier, roll["value"])
            evasion = {"roll": roll, "modifier": escort_evasion_modifier, "sea": sea, "speeds": speeds, **result}
            evaded = result["result"] == "S"
        from game.naval_ice import naval_ice_state

        winter = target["zone"].upper() in naval_ice_state(view)[0]
        count = scatter_losses(gunnery, rounds, evaded, night, radar) * (2 if winter else 1)
        maintenance = SovietNavalMaintenance(view)
        potential = {"window": window, "before_groups": [source, target], "armed": armed,
                     "gunnery": str(gunnery), "rounds": rounds, "evaded": evaded}
        ships, fresh = activity_ships("convoy_engagement", potential) if not screen else (set(), False)
        if ships:
            maintenance.require_assigned(ships)
            maintenance.ledger.activity(ships, window[0], fresh)
        rolls, ground, changes = [], [], {}

        def digit():
            roll = view.dice_service.roll("1D10", purpose="Scattered convoy loss allocation")
            rolls.append(roll)
            return roll["faces"][0]

        def change(uid, after):
            changes[uid] = {"unit_id": uid, "before": view.units[uid], "after": after}

        def ground_loss(item):
            uid = item["unit_id"]
            unit = changes[uid]["after"] if uid in changes else view.units.get(uid)
            if not unit or unit.get("naval_cargo") != defender:
                raise ValueError("The embarked counter does not match the manifest.")
            new_unit, result = (None, None) if count >= sum(lift.values()) else reduced_embarked_unit(view, unit, item)
            points = to_fraction(item["sp"]) - embarked_points(result)
            ground.append({"unit_id": uid, "cargo": result, "counter": new_unit, "sp": str(points)})
            change(uid, new_unit)
            return result

        remaining, cargo = scatter_manifest(lift, target.get("cargo", {}), count, digit, ground_loss)
        for uid in armed if to_fraction(gunnery) > 0 else ():
            unit = view.units[uid]
            change(uid, {**unit, "naval_ammo_spent": unit.get("naval_ammo_spent", 0) + 1})
        for uid, points in remaining.items():
            lost = lift[uid] - points
            if lost:
                unit = view.units[uid]
                change(uid, {**unit, "nsp_losses": unit.get("nsp_losses", 0) + lost} if points else None)
        after_source = {**source, "fuel": source["fuel"] - (0 if screen else rounds)}
        after_target = {**target, "cargo": cargo,
                        "members": [uid for uid in target["members"] if remaining.get(uid, 1)]}
        row = {"window": window, "groups": [attacker, defender], "before_groups": [source, target],
               "after_groups": [after_source, after_target], "gunnery": str(gunnery), "rounds": rounds,
               "evaded": evaded, "night": night, "radar": radar, "losses": sum(lift.values()) - sum(remaining.values()),
               "lift": lift, "armed": armed, "rolls": rolls, "ground_losses": ground,
               "counter_changes": list(changes.values()), "ruling": ruling.strip(), "contact_rules": 1}
        if winter:
            row["winter_line"] = True
        if screen:
            row["screen_engagement"] = screen["engagement"]
        if evasion is not None:
            row["escort_evasion"] = evasion
        if gun_profiles is not None:
            row["calculated_scatter_gunnery"] = gun_profiles
        if light is not None:
            row["lighting"] = light
        pictures = {uid: face_pixmap(item["after"], view.counter_project_dir) for uid, item in changes.items()
                    if item["after"] and item["after"]["hex_key"] is not None}
        append_event(view.action_history, "convoy_engagement", row,
                     f"{target['name']} scattered · {row['losses']} NSP lost")
        # Surviving ship counters retain their current images. Embarked units have no map image.
        view.apply_combat_counter_snapshots(row["counter_changes"], "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
