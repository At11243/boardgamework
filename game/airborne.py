"""Planned and friendly parachute landings, including opposed drops."""
from collections import defaultdict
from copy import deepcopy
from uuid import uuid4

from counters.counter_faces import face_pixmap
from game.movement_sequence import sortie
from game.action_history import append_event, counter_changes
from game.air_transport import AirTransport
from rules.air_operations import aircraft_wing_size, printed_air_range
from rules.air_transport import extended_airlift_available, ground_airlift_load
from maps.mapping_fields import terrain_component_verified
from rules.airborne import (AIRBORNE_PLANNING, disruption_result, glider_capacity, glider_recovery_slots,
                            landing_effect, parachute_capacity, surprise_combat_drm, surprise_modifier, airborne_crash_capture,
                            AMPHIBIOUS_SURPRISE, glider_tug_gsp_capacity, reviewed_airborne_face)
from rules.air_supply import air_supply_ratings, drop_groups
from rules.airborne_plans import (active_breakdown, active_plans, arrived_counter, assigned_drop_sites,
                                 formation_identity, validate_airborne_batches)
from rules.engineering import FORMATION_EVENT
from rules.grand_campaign_arrivals import SEPARATE_PARA_RIFLE_BRIGADES
from rules.logistics import air_supply_available
from rules.foundations import floor_whole, to_fraction
from rules.movement import classify_ground_unit_movement
from rules.sides import nationality_key
from rules.turn_sequence import pending_ground_attacks, phasing_side
from rules.river_cargo import river_landing
from rules.weather import require_amphibious_landing_conditions


def airborne_surprise_options(view, attack):
    window = view.movement_window()
    options = {}
    for uid in attack["attacker_ids"]:
        landing = view.units.get(uid, {}).get("airborne_landing")
        modifier = surprise_modifier(landing, window)
        if modifier is not None:
            options[uid] = modifier
    return options


def amphibious_surprise_options(view, attack):
    """Identify same-turn assaults and the linked attacks of tactical landings."""
    window = view.movement_window()
    side = phasing_side(view.turn_state)
    definitions = view.load_unit_definitions_lookup()
    options = {}
    for uid, unit in view.units.items():
        landing = river_landing(unit, window)
        if not landing or landing.get("settled") or view.campaign_unit_side(definitions.get(unit["type_id"])) != side:
            continue
        if landing.get("follow_through") == list(attack["target_hex"]):
            options[uid] = 4
        elif uid in attack["attacker_ids"] and landing.get("target") == list(attack["target_hex"]):
            options[uid] = 3
    return options


def recorded_airborne_surprise(view, attack):
    history = view.action_history
    return next((entry["payload"] for entry in reversed(history["entries"][:history["cursor"]])
                 if entry["kind"] == "airborne_surprise" and entry["payload"]["attack_id"] == attack["attack_id"]), None)


def resolve_airborne_surprise(view, attack_id, *, manual_faces=None, reviewed_landing=None, landing_conditions=None):
    window = view.movement_window()
    attack = next((item for item in pending_ground_attacks(view.turn_state) if item["attack_id"] == attack_id), None)
    if window[2] != "combat_resolution" or not attack or view.history_blocked():
        raise ValueError("Choose a pending attack during Ground Combat Resolution.")
    from game.tactical_surprise import recorded_tactical_surprise

    if recorded_tactical_surprise(view, attack) is not None:
        raise ValueError("Tactical surprise was already rolled for this attack.")
    airborne = airborne_surprise_options(view, attack)
    amphibious = amphibious_surprise_options(view, attack)
    options = {**amphibious, **airborne}
    if reviewed_landing:
        uid, kind, source = reviewed_landing
        if uid not in attack["attacker_ids"] or kind not in AMPHIBIOUS_SURPRISE or not source.strip():
            raise ValueError("Identify the participating counter and evidence for the same-turn amphibious operation.")
        require_amphibious_landing_conditions(landing_conditions)
        options = {uid: AMPHIBIOUS_SURPRISE[kind]}
    if not options:
        raise ValueError("This attack contains no eligible recent airborne landing.")
    uid = max(options, key=options.get)
    modifier = options[uid]
    roll = view.dice_service.roll("1D10", purpose="Airborne tactical surprise", manual_faces=manual_faces)
    drm = surprise_combat_drm(roll["value"], modifier)
    row = {"window": window, "site": attack["target_hex"], "attack_id": attack_id, "unit_id": uid,
           "side": phasing_side(view.turn_state), "modifier": modifier, "roll": roll, "combat_drm": drm,
           "ruling": "R16a 10.M and 10.N.4.d.v, C16 p11", "counter_changes": []}
    if reviewed_landing:
        row.update(basis="reviewed_amphibious", landing_kind=kind, landing_conditions=landing_conditions, ruling=source.strip())
    elif uid not in airborne:
        row.update(basis="amphibious", ruling="R16a 9.K.4 and 10.M, C16 p11")
    label = view.mapped_hex_reference(tuple(row["site"]))
    branch = "Amphibious" if row.get("basis") else "Airborne"
    append_event(view.action_history, "airborne_surprise", row, f"{label} · {branch} surprise {'gained' if drm else 'failed'}")
    view.history_changed.emit()
    return row


def reviewed_parachute_unit(view, uid, *, glider=False):
    unit = view.units.get(uid)
    if not unit or unit["hex_key"] is None:
        raise ValueError("Select a reviewed ground counter on the map.")
    definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
    face = view.effective_unit_face(unit)
    reviewed_airborne_face(definition, face, glider=glider, type_id=unit["type_id"])
    return unit, definition


def airborne_target(view, site):
    props = view.map_definitions.get(site, {})
    owner = view.hexes.get(site, {}).get("owner_side")
    if owner not in ("axis", "allied") or not terrain_component_verified(props) or props.get("surface") not in ("Land", "Mixed land/water"):
        raise ValueError("Review the land terrain and Axis or Allied ownership of the drop zone.")
    return owner


def crash_cargo_eligible(view, unit, definition):
    if unit["type_id"] in SEPARATE_PARA_RIFLE_BRIGADES:
        return False
    face = view.effective_unit_face(unit)
    kind = definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type")
    descriptors = definition.get("faces", {}).get(face, {}).get("descriptors") or ()
    return (definition.get("review_status") == "Verified" and definition.get("counter_category") == "Ground unit"
            and (kind in ("Airborne", "Glider", "Air Landing", "Mountain Infantry", "Light Infantry")
                 or bool(set(descriptors) & {"Air Droppable", "Mountain"})))


def airborne_plan_attacked(entries, uid, site, side):
    """Reconstruct the cargo's position through intervening ground combat records."""
    for entry in reversed(entries):
        kind = entry["kind"]
        payload = entry.get("payload", {})
        change = next((row for row in counter_changes(entry) if row["unit_id"] == uid), None)
        if change is not None and change["before"] is None:
            break
        before = (change or {}).get("before") or (entry.get("before") if entry.get("unit_id") == uid else None)
        if before is not None:
            site = tuple(before["hex_key"]) if before.get("hex_key") else None
        if kind == "ground_overrun" and uid in payload.get("defenders", ()):
            return True
        if kind not in ("combat_completion", "combat_losses", "combat_retreat", "combat_decisive", "combat_advance", "combat_stavka"):
            continue
        turn = payload["before_turn"]
        if phasing_side(turn) == side or site is None:
            continue
        if any(attack["attack_id"] == payload["attack_id"] and tuple(attack["target_hex"]) == site
               for attack in turn["declared_attacks"]):
            return True
    return False


def assigned_airborne_attacked(entries, plan_index, plan, uid, origin, window):
    intervening = entries[plan_index + 1:]
    if airborne_plan_attacked(intervening, uid, origin, plan["side"]):
        return True
    parent = plan.get("formation") or arrived_counter(entries, plan, window[:2])
    if not parent or not plan.get("components") or plan["components"][0].get("unit_id"):
        return False
    for index, entry in enumerate(intervening):
        if (entry["kind"] == FORMATION_EVENT and (box := entry["payload"])["operation"] == "split"
                and box["formation"] == parent and any(change["unit_id"] == uid for change in box["counter_changes"][1:])):
            site = tuple(box["counter_changes"][0]["before"]["hex_key"])
            return airborne_plan_attacked(intervening[:index], parent, site, plan["side"])
    return False


class Airborne(AirTransport):
    def entries(self):
        history = self.view.action_history
        return history["entries"][:history["cursor"]]

    def planning_window(self, ruling):
        view, window = self.view, self.view.movement_window()
        if view.history_blocked() or window[2] not in AIRBORNE_PLANNING or not ruling.strip():
            raise ValueError("Plan the hostile drop in the preceding friendly Initial Phase and record its evidence.")
        return window, phasing_side(view.turn_state)

    def plan(self, uid, target, *, ruling):
        view = self.view
        window, side = self.planning_window(ruling)
        unit, definition = reviewed_parachute_unit(view, uid, glider=True)
        if reviewed_airborne_face(definition, view.effective_unit_face(unit), glider=True) == "XX":
            raise ValueError("Use the division's breakdown box to plan coordinated drops.")
        if (view.campaign_unit_side(definition) != side or airborne_target(view, target) == side
                or view.ground_supply_status(unit) not in ("General", "Offensive")):
            raise ValueError("Plan the hostile drop in the preceding friendly Initial Phase with the unit in General Supply.")
        row = {"window": window, "side": side, "unit_id": uid, "plan_id": uuid4().hex, "site": list(target),
               "counter_changes": [], "ruling": ruling.strip()}
        return self.record_plan(row, f"{unit['name']} plans a drop at {view.mapped_hex_reference(target)}")

    def plan_division(self, parent, targets, *, ruling):
        """Plan the reviewed breakdown roster, including a division yet to split."""
        from game.formation_changes import FormationChanges
        view = self.view
        window, side = self.planning_window(ruling)
        box = FormationChanges(view).box(parent, "split")
        parent_counter = box["counter_changes"][0]["before"] if box else view.units.get(parent)
        if not parent_counter or not parent_counter["hex_key"]:
            raise ValueError("Choose a friendly air-droppable division or its active breakdown box.")
        roster = active_breakdown(self.entries(), parent)
        if roster and set(targets) != set(roster):
            raise ValueError("Assign a drop hex to every breakdown component.")
        definitions = view.load_unit_definitions_lookup()
        definition = definitions.get(parent_counter["type_id"], {})
        if (reviewed_airborne_face(definition, view.effective_unit_face(parent_counter), glider=True,
                                    type_id=parent_counter["type_id"]) != "XX"
                or view.campaign_unit_side(definition) != side):
            raise ValueError("Use an air-droppable division's breakdown box.")
        for uid in roster.values():
            unit, definition = reviewed_parachute_unit(view, uid, glider=True)
            if view.campaign_unit_side(definition) != side or view.ground_supply_status(unit) not in ("General", "Offensive"):
                raise ValueError("All planned components need friendly General Supply during planning.")
        if not roster:
            if view.ground_supply_status(parent_counter) not in ("General", "Offensive"):
                raise ValueError("Review General Supply for the assembled division during planning.")
            self.review_division_roster(targets, definitions[parent_counter["type_id"]], side)
        return self.division_plan(window, side, targets, ruling, parent=parent, roster=roster)

    def plan_reinforcement(self, type_id, face, reference, target=None, *, ruling, targets=None):
        window, side = self.planning_window(ruling)
        view = self.view
        definition = view.load_unit_definitions_lookup().get(type_id, {})
        if not reference.strip() or face not in ("front", "back") or view.campaign_unit_side(definition) != side:
            raise ValueError("Identify a friendly scheduled counter by its unique Order of Appearance entry and face.")
        size = reviewed_airborne_face(definition, face, glider=True, type_id=type_id)
        arrival = {"type_id": type_id, "face": face, "reference": reference.strip()}
        if size == "XX":
            self.review_division_roster(targets, definition, side)
            return self.division_plan(window, side, targets, ruling, arrival=arrival)
        if targets or airborne_target(view, target) == side:
            raise ValueError("Record one hostile drop hex for an individual reinforcement.")
        row = {"window": window, "side": side, "plan_id": uuid4().hex, "arrival": arrival,
               "site": list(target), "counter_changes": [], "ruling": ruling.strip()}
        return self.record_plan(row, f"Scheduled airborne assault · {reference.strip()}")

    def review_division_roster(self, targets, definition, side):
        if not targets or len(targets) < 2:
            raise ValueError("Record every reviewed component of this division and its target.")
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        for component in targets:
            record = definitions.get(component, {})
            if (reviewed_airborne_face(record, "front", glider=True, type_id=component) not in ("III", "X")
                    or view.campaign_unit_side(record) != side
                    or nationality_key(record.get("nationality") or "") != nationality_key(definition.get("nationality") or "")):
                raise ValueError("The division needs eligible reviewed regiments or brigades of the same nationality.")

    def division_plan(self, window, side, targets, ruling, *, parent=None, roster=None, arrival=None):
        view = self.view
        sites = set(targets.values())
        owners = {airborne_target(view, site) for site in sites}
        if owners == {side}:
            raise ValueError("An entirely friendly operation needs no advance airborne plan.")
        if any(not sites - {site} <= {neighbor for neighbor, _ in view.movement_neighbors(site, {})}
               for site in sites):
            raise ValueError("A coordinated division must land in the same hex or mutually adjacent hexes.")
        components = [{"type_id": type_id, "site": list(site), **({"unit_id": roster[type_id]} if roster else {})}
                      for type_id, site in targets.items()]
        row = {"window": window, "side": side, "plan_id": uuid4().hex, "site": components[0]["site"],
               "components": components, "counter_changes": [], "ruling": ruling.strip(),
               **({"formation": parent} if parent else {"arrival": arrival})}
        return self.record_plan(row, "Planned coordinated divisional airborne assault")

    def record_plan(self, row, description):
        append_event(self.view.action_history, "airborne_plan", row, description)
        self.view.history_changed.emit()
        return row

    def cancel_plan(self, uid, *, ruling):
        view, window = self.view, self.view.movement_window()
        side = phasing_side(view.turn_state)
        plans = active_plans(self.entries(), side, window[0] + 1) | active_plans(self.entries(), side, window[0])
        if uid not in plans:
            uid = next((key for key, (_, plan) in plans.items() if plan.get("unit_id") == uid), uid)
        plan = plans.get(uid, (None, {}))[1]
        if view.history_blocked() or not plan or not ruling.strip():
            raise ValueError("Choose a friendly airborne operation that has yet to fly.")
        identity = {"plan_id": uid} if "plan_id" in plan else {"unit_id": uid}
        row = {"window": window, "side": side, **identity, "site": plan["site"],
               "operation": "cancel", "counter_changes": [], "ruling": ruling.strip()}
        return self.record_plan(row, "Cancelled airborne operation")

    def tow(self, tug_id, glider_id, cargo, definition, side):
        """Check the readiness and rated capacities of one distinct tug and glider."""
        view = self.view
        tug, tug_side, tug_definition, tug_face = self.ready_aircraft(tug_id)
        glider, glider_side, glider_definition, glider_face = self.ready_aircraft(glider_id, towed=True)
        if (tug_id == glider_id or side != tug_side or side != glider_side
                or tug["hex_key"] != cargo["hex_key"] or glider["hex_key"] != cargo["hex_key"]):
            raise ValueError("Use a friendly tug and a distinct friendly glider at the cargo's airbase.")
        if view.movement_window()[0] < glider.get("glider_recovery_turn", 0):
            raise ValueError("This glider is awaiting recovery.")
        tug_ratings = tug_definition["aircraft"][tug_face]
        glider_ratings = glider_definition["aircraft"][glider_face]
        tug_code = (tug_ratings.get("aircraft_type_code") or "").strip().upper()
        if tug_code not in ("T", "HB") or (glider_ratings.get("aircraft_type_code") or "").strip().upper() != "G":
            raise ValueError("A glider requires a Type T transport or Type HB heavy bomber tug.")
        rating = {"unit_id": glider_id, "tug_id": tug_id, "tug_code": tug_code,
                  "tug_range": str(printed_air_range(tug_ratings)), "capacity": glider_ratings.get("capacity_code"),
                  "tug_wings": str(aircraft_wing_size(tug_definition, tug_face)),
                  "glider_wings": str(aircraft_wing_size(glider_definition, glider_face)),
                  "extended": extended_airlift_available(tug_definition)}
        glider_capacity(1, rating)
        if view.counter_housed(cargo) or cargo.get("entrained") or view.overrun_movement_ended(cargo):
            raise ValueError("The ground counter is unavailable to board the glider.")
        return [tug, glider], ground_airlift_load(definition, view.effective_unit_face(cargo),
                                                 airborne_assault=True), rating

    def fly_crash(self, aircraft_id, ground_id, target, *, ruling):
        view, window = self.view, self.view.movement_window()
        aircraft, cargo, side, load, ratings = self.load([aircraft_id], ground_id, crash=True)
        definition = view.load_unit_definitions_lookup()[cargo["type_id"]]
        if not crash_cargo_eligible(view, cargo, definition):
            raise ValueError("Use Para, Glider, Air Landing, Mountain or Light Infantry for a crash landing.")
        if landing_effect(cargo, window).get("player_turn") == window[:2]:
            raise ValueError("This unit already landed this Player Turn.")
        if classify_ground_unit_movement(definition, active_face=view.effective_unit_face(cargo))["value"]["unit_size_symbol"] == "XX":
            raise ValueError("Break down a division before flying its components.")
        history = view.action_history
        capture = history["entries"][history["cursor"] - 1] if history["cursor"] else {}
        if (not ruling.strip() or target not in self.airbases() or not airborne_crash_capture(capture, target, side)
                or target in view.enemy_ground_hexes(side, view.load_unit_definitions_lookup())):
            raise ValueError("Crash-land immediately after friendly ground forces take an enemy airbase.")
        order = sortie(view, side, "airborne_drop", [aircraft_id], target) if window[2] == "movement_ground_and_air" else {}
        rating = ratings[0]
        maximum = to_fraction(rating["printed_range"]) * 2
        distance = self.flight_distances(cargo["hex_key"], [target], maximum, aircraft).get(target)
        capacity = parachute_capacity(distance, ratings)
        if load > capacity:
            raise ValueError("The crash-landing transport lacks capacity for the selected ground counter.")
        stacking = view.evaluate_stacking_at(target, [
            *[uid for uid, unit in view.units.items() if unit["hex_key"] == target], ground_id],
            view.load_unit_definitions_lookup())
        if stacking["status"] != "allowed":
            raise ValueError(stacking["explanation"])
        after = {**cargo, "hex_key": target, "airborne_landing": {
            "player_turn": window[:2], "result": "normal", "planned": False, "method": "crash"},
            "stack_order": max((unit["stack_order"] for unit in view.units.values()
                                if unit["hex_key"] == target), default=-1) + 1}
        changes = [{"unit_id": ground_id, "before": cargo, "after": after},
                   {"unit_id": aircraft_id, "before": aircraft[0], "after": None}]
        picture = face_pixmap(after, view.counter_project_dir)
        row = {"window": window, "side": side, "site": list(target), "distance": distance, "planned": False,
               "occupied": False, "load": str(load), "capacity": str(capacity), "ratings": ratings,
               "modifier": 0, "roll": None, "result": "normal", "ruling": ruling.strip(),
               "crash_capture": capture["action_id"], "counter_changes": changes, "ownership_changes": [], **order}
        append_event(view.action_history, "airborne_drop", row, f"{cargo['name']} · crash landing · transport EET")
        view.apply_combat_counter_snapshots(changes, "after", {ground_id: picture})
        view.stack_changed.emit()
        view.history_changed.emit()
        return row

    def fly_drop(self, aircraft_ids, ground_id, target, *, modifier, ruling, manual_faces=None, glider_id=None,
                 tug_lost=False, gsp_amount=0, gsp_nation=None, gsp_faces=None):
        row = self.prepare_drop(aircraft_ids, ground_id, target, modifier=modifier, ruling=ruling,
                                manual_faces=manual_faces, glider_id=glider_id, tug_lost=tug_lost,
                                gsp_amount=gsp_amount, gsp_nation=gsp_nation, gsp_faces=gsp_faces)
        self.commit_drops([row])
        return row

    def fly_division(self, plan_id, sorties, *, ruling):
        view, window = self.view, self.view.movement_window()
        side = phasing_side(view.turn_state)
        entries = self.entries()
        index, plan = active_plans(entries, side, window[0]).get(plan_id, (None, {}))
        sites = assigned_drop_sites(entries, plan, window[:2]) if formation_identity(plan) else {}
        if not sites or set(sites) != set(sorties):
            raise ValueError("Assign transport to every arriving component of the chosen division plan.")
        launched = set()
        departures = defaultdict(list)
        for uid, flight in sorties.items():
            aircraft = [*flight["aircraft_ids"], *([flight["glider_id"]] if flight.get("glider_id") else [])]
            if len(aircraft) != len(set(aircraft)) or launched.intersection(aircraft):
                raise ValueError("Each aircraft can be assigned to only one of the division's sorties.")
            launched.update(aircraft)
            if uid not in view.units or view.units[uid]["hex_key"] is None:
                raise ValueError("All of the division's planned components must still be available.")
            departures[view.units[uid]["hex_key"]].extend(flight["aircraft_ids"])
        claims = set()
        orders = defaultdict(int)
        rows = []
        for uid, target in sites.items():
            row = self.prepare_drop(ground_id=uid, target=target, ruling=ruling, coordinated=(index, plan),
                                    earlier=rows, **sorties[uid])
            row["batch"] = {"plan_id": plan_id, "index": len(rows), "size": len(sites)}
            row["ownership_changes"] = [change for change in row["ownership_changes"] if tuple(change["key"]) not in claims]
            claims.update(tuple(change["key"]) for change in row["ownership_changes"])
            if after := row["counter_changes"][0]["after"]:
                after["stack_order"] += orders[target]
                orders[target] += 1
            rows.append(row)
        for origin, aircraft_ids in departures.items():
            self.check_launch_capacity(origin, side, aircraft_ids)
        self.commit_drops(rows)
        return rows

    def prepare_drop(self, aircraft_ids, ground_id, target, *, modifier, ruling, manual_faces=None, glider_id=None,
                     tug_lost=False, gsp_amount=0, gsp_nation=None, gsp_faces=None, coordinated=None, earlier=()):
        view, window = self.view, self.view.movement_window()
        cargo, definition = reviewed_parachute_unit(view, ground_id, glider=glider_id is not None)
        if landing_effect(cargo, window).get("player_turn") == window[:2]:
            raise ValueError("This unit already landed this Player Turn.")
        if reviewed_airborne_face(definition, view.effective_unit_face(cargo), glider=glider_id is not None) == "XX":
            raise ValueError("A division must be broken down before an airdrop.")
        side = phasing_side(view.turn_state)
        glider_rating = None
        if glider_id is not None:
            if len(aircraft_ids) != 1 or view.campaign_unit_side(definition) != side:
                raise ValueError("Select one eligible tug and friendly cargo for this glider.")
            aircraft, load, glider_rating = self.tow(aircraft_ids[0], glider_id, cargo, definition, side)
            aircraft_ids = [*aircraft_ids, glider_id]
            ratings = [{"unit_id": uid} for uid in aircraft_ids]
            if type(tug_lost) is not bool or (tug_lost and manual_faces is not None):
                raise ValueError("An eliminated tug loses its glider and cargo before any disruption roll.")
            maximum = floor_whole(to_fraction(glider_rating["tug_range"]) * 3 / 4)
            if glider_rating["extended"]:
                maximum = floor_whole(maximum * to_fraction("3/2"))
        else:
            if tug_lost:
                raise ValueError("Record a lost tug only for a glider flight.")
            aircraft, cargo, side, load, ratings = self.load(aircraft_ids, ground_id, airborne_assault=True)
            maximum = min(to_fraction(item["printed_range"]) for item in ratings) * 2
        if type(gsp_amount) is not int or gsp_amount < 0 or gsp_amount and glider_rating is None:
            raise ValueError("A glider sortie may also load whole GSPs on its Type T tug.")
        order = sortie(view, side, 'airborne_drop', aircraft_ids, target)
        origin = cargo["hex_key"]
        if not ruling.strip() or target == origin or type(modifier) is not int:
            raise ValueError("Select a different drop zone and record its disruption and defense evidence.")
        owner = airborne_target(view, target)
        definitions = view.load_unit_definitions_lookup()
        nation = view.campaign_identity().nation_id(definitions.get(cargo["type_id"], {}).get("nationality"))
        if view.territorial_access(nation, target, "ground") == "blocked":
            raise ValueError("Neutral territory requires reviewed landing permission (R16a 2.F.3).")
        occupied = False
        for unit in view.units.values():
            if unit["hex_key"] != target:
                continue
            definition = definitions.get(unit["type_id"], {})
            if definition.get("review_status") != "Verified":
                raise ValueError("Review all counters at the drop zone before confirming its occupation.")
            if definition.get("counter_category") == "Ground unit":
                allegiance = view.campaign_unit_side(definition)
                if allegiance not in ("axis", "allied"):
                    raise ValueError("Review the ground force's allegiance before dropping into its hex.")
                occupied |= allegiance != side
        entries = self.entries()
        available = active_plans(entries, side, window[0])
        candidates = [value for value in available.values() if ground_id in assigned_drop_sites(entries, value[1], window[:2])]
        if coordinated is None and any(formation_identity(plan) for _, plan in candidates):
            raise ValueError("Use the coordinated division operation, or cancel its alternatives before separate drops.")
        scheduled = next((value for value in candidates if value[1].get("arrival")), None)
        chosen = coordinated or scheduled or next(iter(candidates), None)
        planned = owner != side or coordinated is not None or scheduled is not None and tuple(scheduled[1]["site"]) == target
        if planned:
            plan_index, plan = chosen or (None, {})
            if (not plan or assigned_drop_sites(entries, plan, window[:2]).get(ground_id) != target
                    or view.ground_supply_status(cargo) != "Offensive" or view.get_hex_ezoi_level(origin, side) != "None"):
                raise ValueError("A hostile drop needs last turn's plan, Offensive Supply, and a departure clear of enemy influence.")
            if assigned_airborne_attacked(entries, plan_index, plan, ground_id, origin, window):
                raise ValueError("The hostile drop was cancelled when enemy ground forces attacked its assigned unit (R16a 10.N.3.e).")
        distance = self.flight_distances(origin, [target], maximum, aircraft[:1] if glider_rating else aircraft).get(target, 0)
        if not distance:
            raise ValueError("Review the drop flight’s range and neutral overflight permissions.")
        capacity = glider_capacity(distance, glider_rating) if glider_rating else parachute_capacity(distance, ratings)
        if load > capacity:
            raise ValueError(f"Cargo needs {load} SP. The parachute flight carries {capacity} SP.")
        supply = None
        if gsp_amount:
            if not isinstance(gsp_nation, str) or not gsp_nation.strip():
                raise ValueError("Choose the GSP stockpile nation.")
            tug = aircraft[0]
            glider_rating["supply_rating"] = air_supply_ratings(definitions[tug["type_id"]], view.effective_unit_face(tug), False)
            temperature = (view.evaluate_hex_weather(target).get("value") or {}).get("temperature")
            if temperature not in ("H", "C", "F", "W"):
                raise ValueError("Confirm the drop-zone temperature before booking the tug's GSPs.")
            occupied_air = glider_tug_gsp_capacity(distance, glider_rating, freezing=temperature == "F")
            available = air_supply_available([*entries, *({"kind": "airborne_drop", "payload": item} for item in earlier)],
                                             side, gsp_nation, "",
                                             origin, window[:2], "gsp")
            if gsp_amount > min(available, occupied_air):
                raise ValueError(f"The tug can load up to {min(available, occupied_air)} available GSPs on this route.")
            groups = [] if tug_lost else drop_groups(gsp_amount)
            if gsp_faces is not None and len(gsp_faces) != len(groups):
                raise ValueError("Record one GSP disruption die per group of up to three GSPs.")
            rolls = [view.dice_service.roll("1D10", purpose="Towed flight GSP drop disruption",
                                           manual_faces=None if gsp_faces is None else [gsp_faces[index]])
                     for index in range(len(groups))]
            delivered = sum(group for group, roll in zip(groups, rolls) if roll["value"] + modifier >= 2)
            supply = {"nation": gsp_nation, "origin": list(origin), "amount": gsp_amount,
                      "delivered": delivered, "capacity": occupied_air, "freezing": temperature == "F", "rolls": rolls}
        modifier += 2 if glider_rating else 0
        roll = None if tug_lost else view.dice_service.roll("1D10", purpose="Airborne landing disruption", manual_faces=manual_faces)
        result = "eliminated" if tug_lost else disruption_result(roll["value"], modifier, occupied=occupied)
        landed = {"player_turn": window[:2], "result": result, "planned": planned}
        if occupied:
            landed["assault_hex"] = list(target)
        after = None if result == "eliminated" else {
            **cargo, "hex_key": target, "airborne_landing": landed,
            "stack_order": max((unit["stack_order"] for unit in view.units.values() if unit["hex_key"] == target), default=-1) + 1,
        }
        mission = {"kind": "airborne_drop", "player_turn": window[:2]}
        changes = [{"unit_id": ground_id, "before": cargo, "after": after}]
        due = None
        if glider_rating and not tug_lost:
            due = glider_recovery_slots([*entries, *({"kind": "airborne_drop", "payload": item} for item in earlier)],
                                        side, window[0],
                                        to_fraction(glider_rating["glider_wings"]))
        for unit in aircraft:
            update = None if tug_lost else {**unit, "last_air_mission": mission}
            if due is not None and unit["unit_id"] == glider_id:
                update["glider_recovery_turn"] = due
            changes.append({"unit_id": unit["unit_id"], "before": unit, "after": update})
        owners = []
        if planned and owner != side and not occupied and result == "normal":
            projected = dict(view.units)
            for previous in earlier:
                landed = previous["counter_changes"][0]
                if landed["after"] is not None:
                    projected[landed["unit_id"]] = landed["after"]
            _, claim = view.assess_hex_occupation(target, moving_unit=after, units_by_id=projected)
            if claim:
                owners.append({"key": list(target), "before": owner, "after": claim})
        row = {"window": window, "side": side, "site": list(target), "distance": distance, "planned": planned,
               "occupied": occupied,
               "load": str(load), "capacity": str(capacity), "ratings": ratings,
               "modifier": modifier, "roll": roll, "result": result, "ruling": ruling.strip(),
               "counter_changes": changes, "ownership_changes": owners}
        row.update(order)
        if glider_rating:
            row.update(glider=glider_rating, tug_lost=tug_lost, glider_recovery_turn=due,
                       reviewed_modifier=modifier - 2)
        if supply is not None:
            row["tug_supply"] = supply
        if planned and plan.get("plan_id"):
            row["plan_id"] = plan["plan_id"]
        return row

    def commit_drops(self, rows):
        view = self.view
        original = view.action_history
        staged = {"version": original["version"], "entries": list(original["entries"]), "cursor": original["cursor"]}
        changes, owners = [], []
        for row in rows:
            cargo = row["counter_changes"][0]["before"]
            append_event(staged, "airborne_drop", row, f"{cargo['name']} · {row['result'].replace('_', ' ')}")
            changes.extend(row["counter_changes"])
            owners.extend(row["ownership_changes"])
        if rows[0].get("batch"):
            validate_airborne_batches(staged["entries"], staged["cursor"])
        pictures = {item["unit_id"]: face_pixmap(item["after"], view.counter_project_dir)
                    for item in changes if item["after"]}
        original.update(staged)
        view.apply_combat_counter_snapshots(changes, "after", pictures)
        view.apply_hex_ownership(owners, "after")
        view.stack_changed.emit()
        view.history_changed.emit()
