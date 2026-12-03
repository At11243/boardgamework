"""A recorded surface engagement between two task groups in one sea zone."""
from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.soviet_naval_maintenance import SovietNavalMaintenance
from game.soviet_recovery import soviet_food_effects
from game.naval_spotting import NavalSpotting
from game.naval_task_groups import NavalTaskGroups
from rules.foundations import to_fraction
from rules.naval_combat import (
    HIT_POINTS, SURFACE_SHIPS, change_range, critical_hits, evaded_attack_pairs, gunnery_columns, gunnery_critical_required,
    gunnery_range, gunnery_result, maneuver_efficiencies, maneuver_efficiency_drm, naval_success,
    planned_group_salvos, planned_surface_salvos, surface_gunnery_drms, torpedo_allocation, torpedo_damage, transit_round_status,
    transit_weather_effects,
)
from rules.naval_service import emergency_capability, ordnance_ships, transit_counter_result
from rules.naval_night import contingent_day_torpedoes, night_effects, night_opening, night_trained, polar_night_check
from rules.sides import nationality_key


class NavalTransit:
    def __init__(self, view):
        self.view = view
        self.groups = NavalTaskGroups(view)

    def targets(self, attacker):
        states = self.groups.states()
        source = states.get(attacker)
        busy = self.groups.engagements()
        if not source or source["port"] or not source["members"]:
            return {}
        if attacker in busy:
            ids = busy[attacker]["groups"]
            return {uid: states[uid] for uid in ids if uid != attacker} if ids[0] == attacker else {}
        if "Task Force" not in source["kind"] or source["fuel"] == 0:
            return {}
        if self.groups.needs_emergency([self.view.units.get(uid) for uid in source["members"]]):
            return {}
        side = self.groups.group_side(attacker)
        spotting = NavalSpotting(self.view)
        spotted = spotting.spotted_groups(side)
        window = self.view.movement_window()
        unavailable = {row["target"] for row in spotting.attempts()
                       if row["window"] == window and row["spotter"] == attacker and not row["spotted"]}
        history = self.view.action_history
        for entry in history["entries"][:history["cursor"]]:
            if entry["kind"] not in ("convoy_engagement", "naval_transit") or entry["payload"]["window"] != window:
                continue
            row = entry["payload"]
            if entry["kind"] == "convoy_engagement":
                if row["groups"][0] == attacker:
                    unavailable.add(row["groups"][1])
            else:
                unavailable.update(evader for opponent, evader in evaded_attack_pairs(row) if opponent == attacker)
        return {uid: state for uid, state in states.items() if uid in spotted and uid not in busy and uid not in unavailable
                and state["members"] and not state["port"] and state["zone"].upper() == source["zone"].upper()}

    def ship_ratings(self, group):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        result = {}
        for uid in group["members"]:
            unit = view.units.get(uid)
            definition = definitions.get(unit["type_id"], {}) if unit else {}
            ratings = definition.get("naval", {}).get(view.effective_unit_face(unit), {}) if unit else {}
            if (not unit or unit["hex_key"] != tuple(group["site"]) or definition.get("review_status") != "Verified"
                    or (ratings.get("ship_type") or "").upper() not in SURFACE_SHIPS
                    or "flotilla" in (definition.get("unit_type") or "").casefold()):
                raise ValueError("This workflow needs intact manifests of reviewed ordinary surface combatants.")
            protection, speed = (to_fraction(ratings.get(name)) for name in ("protection", "tactical_speed"))
            if protection.denominator != 1 or not 1 <= protection <= len(HIT_POINTS) or speed <= 0:
                raise ValueError("Review the ship's protection and tactical speed.")
            try:
                torpedo = to_fraction(ratings.get("torpedo"))
            except ValueError:
                torpedo = None
            result[uid] = {"protection": int(protection), "code": ratings["ship_type"].upper(),
                           "speed": str(max(0, speed * emergency_capability(unit) - unit.get("naval_hits", 0))),
                           "ammo": unit.get("naval_ammo_spent", 0), "hull_hits": unit.get("naval_hits", 0),
                           "torpedo": int(torpedo) if torpedo is not None and torpedo.denominator == 1 and torpedo >= 0 else None,
                           "torpedo_spent": unit.get("naval_torpedo_spent", 0),
                           "nation": nationality_key(definition.get("nationality") or "")}
        return result

    def fire_profile(self, uid, target, definitions):
        view = self.view
        unit = view.units.get(uid)
        if not unit:
            raise ValueError("Choose an armed ship and its gunnery target.")
        definition = definitions.get(unit["type_id"], {})
        face = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
        try:
            printed = to_fraction(face.get("gunnery")) * emergency_capability(unit)
        except (ValueError, ZeroDivisionError) as error:
            raise ValueError(f"Review the printed gunnery for {unit['name']}.") from error
        return {"source": uid, "target": target, "printed_gunnery": str(printed),
                "hull_hits": unit.get("naval_hits", 0), "ngs_spent": bool(unit.get("naval_ngs_spent"))}

    def calculated_fire(self, sources, volleys):
        definitions = self.view.load_unit_definitions_lookup()
        plan = [None, None]
        for index, uid in sources.items():
            if uid is None:
                continue
            if index not in (0, 1) or index not in volleys:
                raise ValueError("Choose an armed ship and its gunnery target.")
            plan[index] = self.fire_profile(uid, volleys[index][0], definitions)
        return plan

    def group_fire_plan(self, orders):
        if not isinstance(orders, list) or len(orders) != 2 or any(not isinstance(side, list) for side in orders):
            raise ValueError("Choose the gunnery allocations for both sides.")
        definitions = self.view.load_unit_definitions_lookup()
        plan = [[], []]
        for index, allocations in enumerate(orders):
            for row in allocations:
                if (not isinstance(row, dict) or any(not isinstance(row.get(field), str)
                                                     for field in ("source", "target", "share"))):
                    raise ValueError("Choose a firing ship, target and gunnery share.")
                profile = self.fire_profile(row["source"], row["target"], definitions)
                plan[index].append({**profile, "share": row["share"], "modifier": row.get("modifier"),
                                    "critical_drm": row.get("critical_drm")})
                if "environment" in row:
                    plan[index][-1]["environment"] = row["environment"]
        return plan

    def recorded_conditions(self, attacker):
        if prior := self.groups.engagements().get(attacker):
            return prior.get("conditions", {})
        source = self.groups.states().get(attacker)
        weather = (self.view.evaluate_hex_weather(tuple(source["site"])).get("value") or {}) if source else {}
        return {"weather": weather.get("weather"), "sea": weather.get("sea_condition")}

    def weather_zone(self, site):
        weather = self.view.evaluate_hex_weather(site).get("value") or {}
        return weather.get("zone") or self.view.map_definitions.get(site, {}).get("weather_zone")

    def night_capability(self, group):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        members = group.get("members", ())
        trained = bool(members) and all(night_trained(definitions.get(view.units[uid]["type_id"], {}).get("nationality"),
                                                    view.turn_state["year"], view.turn_state["month"]) for uid in members)
        return "NNCT" if trained else "Untrained"

    def resolve(self, attacker, defender, *, withdrawals, volleys, combat_range, ruling, manual_faces=None,
                fire_sources=None, range_orders=None, torpedo_orders=None, weather=None, sea=None, gunnery_rules=None,
                gunnery_orders=None, gunnery_environment=None, maneuver_navies=None, night_order=None):
        view = self.view
        window = self.groups.require_window()
        targets = self.targets(attacker)
        if defender not in targets or not ruling.strip():
            raise ValueError("Choose a spotted opposing group in the same sea zone and record the combat evidence.")
        groups = (attacker, defender)
        states = self.groups.states()
        before = [states[uid] for uid in groups]
        prior = self.groups.engagements().get(attacker)
        number = prior["round"] + 1 if prior else 1
        if prior and prior["window"] != window:
            raise ValueError("Resolve the current combat during its naval segment.")
        if prior and ("calculated_fire" in prior) != (fire_sources is not None):
            raise ValueError("Keep the gunnery method used to start this engagement.")
        if prior and ("group_fire" in prior) != (gunnery_orders is not None):
            raise ValueError("Keep the gunnery allocation method used to start this engagement.")
        if prior and prior.get("gunnery_rules") != gunnery_rules:
            raise ValueError("Keep the gunnery rules recorded at the start of this engagement.")
        if gunnery_rules is not None and ((fire_sources is None and gunnery_orders is None) or not isinstance(gunnery_rules, dict)
                                         or type(gunnery_rules.get("full_secondary")) is not bool):
            raise ValueError("Choose calculated gunnery and review the optional secondary-battery rule.")
        if gunnery_orders is not None and (fire_sources is not None or gunnery_rules is None):
            raise ValueError("Group allocations require one calculated gunnery method.")
        conditions = self.recorded_conditions(attacker)
        if not prior:
            conditions = {"weather": conditions.get("weather") or weather, "sea": conditions.get("sea") or sea}
        opening, weather_bonus = transit_weather_effects(conditions.get("weather"), conditions.get("sea"))
        if not prior and opening is not None:
            combat_range = opening
        if prior and combat_range != prior["range"]:
            raise ValueError("Use the recorded opening range when continuing an engagement.")
        range_orders = [None, None] if range_orders is None else range_orders
        torpedo_orders = [None, None] if torpedo_orders is None else torpedo_orders
        if not isinstance(torpedo_orders, list) or len(torpedo_orders) != 2:
            raise ValueError("Record the torpedo orders for both divisions.")
        date = tuple(view.turn_state[key] for key in ("year", "month", "half"))
        famine = soviet_food_effects(view).famine
        efficiencies = maneuver_efficiencies(date[0], maneuver_navies, soviet_famine=famine)
        if gunnery_environment is not None:
            if not isinstance(gunnery_environment, list) or len(gunnery_environment) != 2:
                raise ValueError("Review the gunnery chart selections for both sides.")
            for profile in gunnery_environment:
                surface_gunnery_drms(date[0], conditions.get("sea"), profile, soviet_famine=famine)
        ratings = [self.ship_ratings(group) for group in before]
        speeds = [min(to_fraction(ship["speed"]) for ship in manifest.values()) / (4 if group["fuel"] == 0 else 1)
                  for group, manifest in zip(before, ratings)]
        armed = ordnance_ships(ratings, prior.get("armed") if prior else None)
        fire_plan = None if fire_sources is None else self.calculated_fire(fire_sources, volleys)
        group_plan = None if gunnery_orders is None else self.group_fire_plan(gunnery_orders)
        dice = iter(manual_faces) if manual_faces is not None else None

        def roll(purpose):
            return view.dice_service.roll("1D10", purpose=purpose, manual_faces=None if dice is None else [next(dice, None)])

        night = prior.get("night_combat") if prior else None
        if not prior:
            zone = self.weather_zone(tuple(before[0]["site"]))
            if night_order is None and polar_night_check(date[1], zone):
                night_order = {"requested": False, "capabilities": [self.night_capability(group) for group in before],
                               "polar_modifier": efficiencies[0] or 0, "choice": "Long"}
            if night_order is not None:
                night = night_opening(night_order, date[1], zone, combat_range, roll)
                combat_range = night["range"]
            elif combat_range not in ("Long", "Short"):
                raise ValueError("Choose a valid daytime opening range.")
        bands = prior.get("next_bands", [combat_range] * 2) if prior else [combat_range] * 2
        if not prior and night and night["roll"] and isinstance(range_orders, list):
            # Orders chosen before the opening check are conditional on the band that actually opens.
            unavailable = {"Long": "Open", "Torpedo": "Close"}.get(combat_range)
            if unavailable:
                range_orders = [None if isinstance(order, dict) and order.get("direction") == unavailable else order
                                for order in range_orders]
        night_by_side = [night_effects(night, index) for index in (0, 1)]

        retreat = []
        for index, drm in sorted(withdrawals.items()):
            if index not in (0, 1) or type(drm) is not int:
                raise ValueError("Review a whole-number evasion or disengagement DRM for each withdrawing group.")
            if number > 1 and bands[index] == "Torpedo":
                raise ValueError("Open out of Torpedo range before attempting disengagement.")
            if len(withdrawals) == 2:
                retreat.append({"group": index, "result": "S"})
                continue
            difference = speeds[index] - speeds[1 - index]
            efficiency = maneuver_efficiency_drm(efficiencies, index, relative=number > 1)
            night_drm = night_by_side[index]["evasion"] if number == 1 else 0
            check = roll("Naval evasion" if number == 1 else "Naval disengagement")
            retreat.append({"group": index, "speed_drm": str(difference), "modifier": drm, "roll": check,
                            "result": naval_success(check["value"], drm + difference + weather_bonus + (efficiency or 0) + night_drm)})
            if efficiency is not None:
                retreat[-1]["efficiency_drm"] = efficiency
            if night_drm:
                retreat[-1]["night_drm"] = night_drm
        initial_status = transit_round_status(number, retreat, [], before)
        if initial_status != "evaded":
            maintenance = SovietNavalMaintenance(view)
            participants = {uid for group in before for uid in group["members"]}
            maintenance.require_assigned(participants)
            maintenance.ledger.activity(participants, window[0], number == 1)
        answering = {1 - row["group"] for row in retreat if row["result"] == "F*"}
        entitled = {0, 1} if initial_status == "engaged" else answering if number > 1 and len(retreat) == 1 else set()
        shot_range = gunnery_range(bands, initial_status == "engaged")
        salvos = planned_surface_salvos(fire_plan, ratings, armed, shot_range,
                                       full_secondary=bool(gunnery_rules and gunnery_rules["full_secondary"])
                                       ) if fire_plan is not None else {}
        group_salvos = planned_group_salvos(group_plan, ratings, armed, shot_range,
                                            full_secondary=gunnery_rules["full_secondary"]) if group_plan is not None else {}
        firing = entitled.intersection(salvos) if fire_plan is not None else {
            index for index in entitled if armed[index]
        }
        if group_plan is None and not firing.issubset(volleys):
            raise ValueError("Review one gunnery allocation for each side entitled to fire.")
        volleys = {index: volley for index, volley in volleys.items() if index in firing}
        after = [{**group, "members": list(group["members"]),
                  "fuel": max(0, group["fuel"] - int(bool(entitled)))} for group in before]
        shots, damage = [], {}
        fire_entries = []
        if group_plan is not None:
            for index in sorted(entitled.intersection(group_salvos)):
                fire_entries.extend((index, attack["target"], 0, attack["modifier"], False, attack["critical_drm"], attack)
                                    for attack in group_salvos[index])
        else:
            fire_entries = [(index, *settings, None) for index, settings in sorted(volleys.items())]
        for index, target, net, drm, critical, critical_drm, attack in fire_entries:
            if target not in ratings[1 - index] or type(drm) is not int or type(critical) is not bool or type(critical_drm) is not int:
                raise ValueError("Record a valid opposing target and reviewed gunnery and critical DRMs.")
            protection = ratings[1 - index][target]["protection"]
            source_uid = fire_plan[index]["source"] if fire_plan is not None else None
            columns = [salvos[index]["net"] if fire_plan is not None else net]
            calculation = attack or salvos.get(index)
            sources = attack["sources"] if attack else [source_uid] if source_uid else []
            if gunnery_rules:
                columns = gunnery_columns(calculation["effective"], protection)
            modifier = drm + (4 if before[1 - index]["fuel"] == 0 else 0)
            modifier += night_by_side[index]["gunnery"]
            if attack:
                modifier += attack["split_drm"] + attack["interference_drm"]
            chart_drm = None
            if gunnery_environment is not None:
                profile = attack.get("environment", gunnery_environment[index]) if attack else gunnery_environment[index]
                chart_drm = surface_gunnery_drms(date[0], conditions.get("sea"), profile, soviet_famine=famine)
                modifier += sum(chart_drm.values())
            for column in columns:
                shot = roll("Naval gunnery")
                result, hits = gunnery_result(column, protection, shot["value"], modifier)
                check = critical and hits and (result == "2H*" or protection in (3, 4))
                if gunnery_rules:
                    check = any(gunnery_critical_required(result, hits, protection, ratings[index][uid]["code"],
                                                          ratings[1 - index][target]["code"]) for uid in sources)
                check = check or hits and night_by_side[index]["critical"]
                critical_roll = roll("Naval critical hit") if check else None
                if critical_roll:
                    hits += critical_hits(critical_roll["value"], critical_drm, protection)
                shots.append({"group": index, "target": target, "net": column, "modifier": drm, "roll": shot, "result": result,
                              "range": shot_range, "protection": protection,
                              "hits": hits, "critical": critical_roll, "critical_drm": critical_drm})
                if source_uid is not None:
                    shots[-1].update(source=source_uid, calculation=calculation)
                if attack:
                    shots[-1]["calculation"] = attack
                if chart_drm is not None:
                    shots[-1]["chart_drm"] = chart_drm
                if hits:
                    damage[target] = damage.get(target, 0) + hits
        expending = {uid for index in firing for uid in armed[index]} if number == 1 else set()
        previous_fire = set(prior.get("fired_ships", ())) if prior else set()
        if fire_plan is not None:
            expending = {shot["source"] for shot in shots} - previous_fire
        elif group_plan is not None:
            expending = {uid for shot in shots for uid in shot["calculation"]["sources"]} - previous_fire
        torpedoes, torpedo_spent, torpedo_hits = [None, None], {}, {}
        if initial_status == "engaged":
            for index, order in enumerate(torpedo_orders):
                if order is None or contingent_day_torpedoes(night, number):
                    continue
                allocation = torpedo_allocation(order, index, bands, ratings, damage, date)
                if allocation is None:
                    continue
                attack, target, defect = allocation
                result = torpedo_damage(attack, target["protection"], target["code"], defect, roll, night=night_by_side[index])
                torpedoes[index] = {**attack, **result}
                torpedo_spent[attack["source"]] = attack["attacks"]
                if result["hits"]:
                    torpedo_hits[attack["target"]] = result["hits"]
        damage = {uid: damage.get(uid, 0) + torpedo_hits.get(uid, 0) for uid in damage.keys() | torpedo_hits.keys()}
        changes = []
        for index, manifest in enumerate(ratings):
            for uid, ship in manifest.items():
                if uid not in damage and uid not in expending and uid not in torpedo_spent:
                    continue
                unit = view.units[uid]
                snapshot = transit_counter_result(unit, ship, damage.get(uid, 0), uid in expending)
                if snapshot is None:
                    after[index]["members"].remove(uid)
                elif uid in torpedo_spent:
                    snapshot["naval_torpedo_spent"] = ship["torpedo_spent"] + torpedo_spent[uid]
                changes.append({"unit_id": uid, "before": unit, "after": snapshot})
        status = transit_round_status(number, retreat, shots, after)
        next_bands, range_checks = change_range(
            bands, range_orders if status == "engaged" else [None, None], after, ratings, damage, roll,
            efficiencies=efficiencies, night_drm=night_by_side[0]["range"])
        if dice is not None and next(dice, None) is not None:
            raise ValueError("Supply one die digit per actual naval roll.")
        row = {"groups": list(groups), "window": window, "round": number, "before_groups": before, "after_groups": after,
               "range": combat_range, "withdrawals": retreat, "shots": shots, "status": status, "ruling": ruling.strip(),
               "counter_changes": changes, "ordnance": ratings, "armed": armed, "bands": bands,
               "next_bands": next_bands, "range_checks": range_checks, "range_orders": range_orders,
               "torpedo_orders": torpedo_orders, "torpedoes": torpedoes, "date": list(date), "contact_rules": 1}
        if fire_plan is not None:
            row.update(calculated_fire=fire_plan, prior_fired_ships=sorted(previous_fire),
                       fired_ships=sorted(previous_fire | expending))
        if group_plan is not None:
            row.update(group_fire=group_plan, prior_fired_ships=sorted(previous_fire),
                       fired_ships=sorted(previous_fire | expending))
        if any(conditions.values()):
            row["conditions"] = conditions
        if gunnery_rules is not None:
            row["gunnery_rules"] = gunnery_rules
        if gunnery_environment is not None:
            row["gunnery_environment"] = gunnery_environment
        if maneuver_navies is not None:
            row["maneuver_navies"] = maneuver_navies
        if famine:
            row["soviet_famine"] = True
        if night is not None:
            row["night_combat"] = night
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir) for change in changes if change["after"]}
        append_event(view.action_history, "naval_transit", row, f"{before[0]['name']} vs {before[1]['name']} · {status}")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
