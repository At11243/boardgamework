"""Record reviewed strategic sorties, Berlin hits, and oil repair work."""

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.airbase_strike import AirbaseStrike
from game.movement_sequence import sortie
from rules.sides import nationality_key
from rules.foundations import to_fraction
from rules.strategic_strike import (OIL_THRESHOLDS, SIGNIFICANT_DAMAGE_SUCCESS, STRATEGIC_STRIKE, flight_factors, oil_damage,
                                    oil_repair_commitments, oil_state, oil_strike_hits, targeted_factors)
from rules.turn_sequence import phasing_side


OIL_TYPES = {"Oil Field": "oilfield", "Oilfield": "oilfield", "Oil Refinery": "production",
             "Synthetic Fuel Plant": "production", "Oil Production Facility": "production"}
FLYING_WEATHER = {"G": "Good", "P": "Poor", "S": "Severe"}
WESTERN_HEAVIES = {"united kingdom", "britain", "british", "united states", "united states of america", "usa",
                   "canada", "australia", "new zealand", "commonwealth", "south africa", "india"}


def recorded_flying_weather(view, site):
    return FLYING_WEATHER.get((view.evaluate_hex_weather(site).get("value") or {}).get("weather"))


def oil_facilities(view):
    definitions = view.load_unit_definitions_lookup()
    return {uid: (unit, OIL_TYPES[definition["unit_type"]]) for uid, unit in view.units.items()
            if unit["hex_key"] is not None and (definition := definitions.get(unit["type_id"], {})).get("review_status") == "Verified"
            and definition.get("unit_type") in OIL_TYPES}


def refine_oil(view, oilfield, refinery, *, amount, nation, ruling):
    from game.resource_logistics import ResourceLogistics

    fields = oil_facilities(view)
    definitions = view.load_unit_definitions_lookup()
    side = phasing_side(view.turn_state)
    capacity = []
    sites = []
    for uid, kind in ((oilfield, "Oil Field"), (refinery, "Oil Refinery")):
        if uid not in fields:
            raise ValueError("Select reviewed oilfield and refinery counters from the Order of Battle.")
        unit, _ = fields[uid]
        definition = definitions[unit["type_id"]]
        if (definition.get("unit_type") not in (("Oil Field", "Oilfield") if kind == "Oil Field" else (kind,))
                or view.hexes.get(unit["hex_key"], {}).get("owner_side") != side):
            raise ValueError("Both oil facilities must be of the selected type and friendly owned.")
        category = to_fraction(definition.get("industry", {}).get("printed_category"))
        if category < 1 or category.denominator != 1:
            raise ValueError("Review the facility's printed oil category.")
        capacity.append(int(category))
        sites.append(unit["hex_key"])
    stock = ResourceLogistics(view)
    row = stock.row(nationality_key(nation or ""), sites[1], "refine_oil", ruling)
    points = to_fraction(amount)
    row.update(oilfield=oilfield, refinery=refinery, oil_site=list(sites[0]), field_category=capacity[0],
               refinery_category=capacity[1], oil_points=str(points), fuel_points=str(points * 200),
               side_order=list(view.turn_state["side_order"]))
    stock.record(row, f"Refined {points} Oil Points into {points * 200} Fuel Points")
    return row


class DaylightOilFlight(AirbaseStrike):
    opening_airbase_attack = False

    def available(self):
        return (bool(self.view.board_records) and not self.view.history_blocked()
                and self.view.movement_window()[2] == "movement_ground_and_air")

    def operational(self, unit, definition, ratings):
        raw = ratings.get("strategic_bombing")
        if raw in (None, "", "N/A", "Unknown") or to_fraction(raw) <= 0:
            raise ValueError("This aircraft needs a reviewed positive strategic bombing rating.")
        return to_fraction(raw)

    def rating(self, uid, target):
        unit, side, definition, face = self.ready_aircraft(uid)
        ratings = definition["aircraft"][face]
        if side != phasing_side(self.view.turn_state):
            raise ValueError("Only the phasing side launches the daylight oil raid.")
        code = (ratings.get("aircraft_type_code") or "").strip().upper()
        codes = set(code.split("/"))
        heavy = bool(codes & {"HB", "NHB"}) or (bool(codes & {"B", "NB"}) and
                "Heavy" in definition.get("faces", {}).get(face, {}).get("descriptors", []))
        if not codes & {"B", "NB", "HB", "NHB"}:
            raise ValueError("Choose a Type B bomber covered by the C16 daylight accuracy chart.")
        faction = nationality_key(definition.get("nationality") or "")
        group = "western_hb" if heavy and faction in WESTERN_HEAVIES else "other_bombers"
        return unit, side, {**self.bombing_load(unit, target, definition, face), "bomber_group": group}

    def record(self, facility, committed, *, reference, ruling, confirmed, defense=None, defense_faces=None,
               weather="", hit_faces=None, damage_faces=None, duration_faces=None):
        target = oil_facilities(self.view).get(facility)
        side = phasing_side(self.view.turn_state)
        site = target[0]["hex_key"] if target else None
        owner = self.view.hexes.get(site, {}).get("owner_side")
        if not self.available() or owner not in ("axis", "allied") or owner == side or not committed:
            raise ValueError("Select ready bombers and an opposing reviewed oil facility.")
        if not reference.strip() or not ruling.strip() or not confirmed:
            raise ValueError("Confirm the mission reference and reviewed Heavy AA and operating evidence before rolling.")
        check_unique_reference(self.view, reference)
        sortie(self.view, side, STRATEGIC_STRIKE, committed, site)
        loads, reports, changes, _ = self.resolve_flight(site, side, committed, defense, defense_faces,
                                                         mission_kind="strategic_bombing")
        return record_strategic_strike(self.view, "oil", facility=facility, reference=reference, ruling=ruling, confirmed=confirmed,
                                       weather=weather, hit_faces=hit_faces, damage_faces=damage_faces, duration_faces=duration_faces,
                                       flight={"loads": loads, "defense": reports, "counter_changes": list(changes.values())})


def check_unique_reference(view, reference):
    history = view.action_history
    if any(entry["kind"] == STRATEGIC_STRIKE and entry["payload"]["operation"] != "repair"
           and entry["payload"]["reference"].casefold() == reference.strip().casefold()
           for entry in history["entries"][:history["cursor"]]):
        raise ValueError("This strategic mission reference was already recorded.")


def record_strategic_strike(view, operation, *, reference="", ruling, confirmed, facility=None, targeted="0",
                              bomber_group="", weather="", berlin_hits=None, hit_faces=None, damage_faces=None, duration_faces=None,
                              flight=None):
    window, side = view.movement_window(), phasing_side(view.turn_state)
    if not view.board_records or view.history_blocked() or not confirmed or not ruling.strip():
        raise ValueError("Confirm the reviewed strategic mission or repair evidence.")
    date = [view.turn_state[key] for key in ("year", "month", "half")]
    row = {"operation": operation, "window": window, "side": side, "date": date, "reference": reference.strip(), "ruling": ruling.strip()}
    if operation in ("oil", "berlin"):
        if window[2] != "movement_ground_and_air" or not reference.strip():
            raise ValueError("Record a unique mission reference during Ground and Air Movement.")
        check_unique_reference(view, reference)
    if operation == "berlin":
        if side != "allied":
            raise ValueError("Only the Allied side has a chart award for confirmed Berlin hits.")
        row["hits"] = berlin_hits
    elif operation in ("oil", "repair"):
        target = oil_facilities(view).get(facility)
        if not target:
            raise ValueError("Choose an on-map oil facility with a reviewed order-of-battle counter.")
        unit, kind = target
        site = unit["hex_key"]
        if flight is not None:
            row.update(sortie(view, side, STRATEGIC_STRIKE, [load["unit_id"] for load in flight["loads"]], site))
        owner = view.hexes.get(site, {}).get("owner_side")
        if owner not in ("axis", "allied") or (owner == side) != (operation == "repair"):
            raise ValueError("Bomb an opposing oil facility or repair one under friendly control.")
        row.update(facility=facility, name=unit["name"], site=list(site), kind=kind)
        history = view.action_history
        entries = history["entries"][:history["cursor"]]
        state = oil_state(entries, facility)
        if operation == "repair":
            if window[2] != "initial_administration":
                raise ValueError("Begin or continue oil repair during the owning Initial Phase.")
            if state["required"] <= state["completed"] or state["last_repair"] == window[0]:
                raise ValueError("Repair at most one turn of outstanding damage per Game Turn.")
            definitions = view.load_unit_definitions_lookup()
            from game.engineer_support import live_engineer_support

            committed = oil_repair_commitments(entries, window[0])
            committed.update(member["unit_id"] for order in live_engineer_support(view).values() for member in order["engineers"])
            engineers = []
            for uid, item in view.units.items():
                definition = definitions.get(item["type_id"], {})
                if (item["hex_key"] != site or definition.get("review_status") != "Verified"
                        or view.campaign_unit_side(definition) != side or item.get("entrained") or uid in committed):
                    continue
                face = view.effective_unit_face(item)
                kind_label = definition.get("faces", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type")
                if kind_label == "Construction Engineer":
                    engineers.append((uid, view.combat_stacking_points(definition, face, item["name"])))
            if sum(points for _, points in engineers) < 2:
                raise ValueError("Oil repair requires at least 2 SP of friendly construction engineers at the facility.")
            row["engineers"] = {}
            allocated = 0
            for uid, points in sorted(engineers, key=lambda item: (-item[1], item[0])):
                row["engineers"][uid] = str(points)
                allocated += points
                if allocated >= 2:
                    break
        else:
            weather = recorded_flying_weather(view, site) or weather
            if flight:
                loads = flight["loads"]
                targeted = sum(to_fraction(load["delivered"]) for load in loads)
                factors = flight_factors([(load["delivered"], load["bomber_group"]) for load in loads], date[0], weather)
                dispersed = flight_factors([(load["dispersed"], load["bomber_group"]) for load in loads], date[0], weather)
                row.update(flight, dispersed_factors=dispersed)
            else:
                factors = targeted_factors(targeted, date[0], weather, bomber_group)
            roll = view.dice_service.roll("percentile", purpose="Strategic oil bombing fractional hit",
                                         manual_faces=hit_faces) if factors % OIL_THRESHOLDS[kind] else None
            hits = oil_strike_hits(kind, factors, roll["value"] if roll else None)
            checks = hits // 5
            if damage_faces is not None and len(damage_faces) != checks:
                raise ValueError("Supply one significant-damage die digit per five hits.")
            success = [view.dice_service.roll("1D10", purpose="Significant oil damage",
                                            manual_faces=None if damage_faces is None else [damage_faces[index]])
                       for index in range(checks)]
            count = min(3 - state["segments"], sum(roll["value"] >= SIGNIFICANT_DAMAGE_SUCCESS for roll in success))
            if duration_faces is not None and len(duration_faces) != count:
                raise ValueError("Supply one repair-duration die for each new significant damage.")
            duration = [view.dice_service.roll("1D10", purpose="Oil repair duration",
                                             manual_faces=None if duration_faces is None else [duration_faces[index]])
                        for index in range(count)]
            new, turns = oil_damage(kind, hits, state["segments"], success, duration)
            row.update(targeted=str(to_fraction(targeted)), bomber_group=bomber_group, weather=weather,
                       factors=factors, roll=roll, hits=hits, previous_damage=state["segments"],
                       success=success, duration=duration, new_damage=new, added_turns=turns)
    else:
        raise ValueError("Choose a strategic strike or oil repair operation.")
    changes = row.get("counter_changes", [])
    pictures = {item["unit_id"]: face_pixmap(item["after"], view.counter_project_dir) for item in changes if item["after"]}
    append_event(view.action_history, STRATEGIC_STRIKE, row, f"Strategic bombing · {row.get('name', 'Berlin')} · {operation}")
    if changes:
        view.apply_combat_counter_snapshots(changes, "after", pictures)
        view.stack_changed.emit()
    view.history_changed.emit()
    return row
