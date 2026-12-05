"""Campaign administration of ordinary on-map airbases (R16a 4.B.3–5)."""
from copy import deepcopy
from fractions import Fraction

from counters.counter_faces import face_pixmap
from game.action_history import append_event, counter_changes
from rules.air_operations import (AIRPORT_CAPACITY, airbase_escape_modifier, aircraft_wing_size, basing_facilities,
                                  MUD_DEVELOPED, MUD_OUTSIDE, muddy_runway_capacity, operational_air_capacity,
                                  printed_air_range, remove_airbase_capacity)
from rules.engineering import ENGINEERING_EVENT
from rules.foundations import to_fraction
from rules.naval_gunfire import recorded_bombardments
from rules.sides import nationality_key
from maps.mapping_fields import details_component_verified, terrain_component_verified
from rules.opening_setup import on_map_location_id
from rules.turn_sequence import current_substep, phasing_side, unit_stacking_points


def airbase_updates(entry):
    row = entry.get("payload", {})
    if entry["kind"] in ("airbase_operation", "airbase_strike", ENGINEERING_EVENT) and "after_base" in row:
        yield tuple(row["site"]), row["after_base"]
    elif entry["kind"] == "naval_gunfire":
        for attack in recorded_bombardments(row):
            if attack["target"] == "airbase":
                yield tuple(attack["site"]), attack["after_base"]


def recorded_airbase(view, key):
    history = view.action_history
    return next((state for entry in reversed(history["entries"][:history["cursor"]])
                 for site, state in airbase_updates(entry) if site == key), None)


def enemy_airbase_occupants(view, site, side):
    from game.turn_handoff import airborne_before_return

    definitions = view.load_unit_definitions_lookup()
    airborne = airborne_before_return(view)
    for uid, unit in view.units.items():
        if unit.get("hex_key") != site or uid in airborne:
            continue
        definition = definitions.get(unit["type_id"], {})
        category = definition.get("counter_category")
        if category in (None, "", "Unknown") or (category in ("Ground unit", "Air unit")
                and (definition.get("review_status") != "Verified" or view.campaign_unit_side(definition, unit) != side)):
            yield uid


def commando_landing_allowed(view, site, side, state=None):
    state = recorded_airbase(view, site) if state is None else state
    seizure = (state or {}).get("commando_seizure", {})
    return (bool(seizure) and state["side"] == seizure["side"] == side and not state.get("removed")
            and seizure["window"] == view.movement_window() and not any(enemy_airbase_occupants(view, site, side)))


def airbase_launch_capacity(view, key, side, ready=None):
    from game.air_quartermaster import runway_reservation

    if ready is None:
        from game.air_readiness import AirReadiness

        ready = AirReadiness(view, key).saved(side) or {}
    conditions = recorded_airbase(view, key) or ready
    if conditions:
        capacity = available_engineered_air_capacity(view, key, conditions, ready.get("supply_status"))
        return capacity - runway_reservation(view, key, capacity)
    return None


def muddy_runway_closure(view, key, state, *, staffed=True):
    """Find closure by facility from the live weather and the undamaged runway ratings."""
    if (not state or state.get("removed") or state.get("water_only")
            or not (view.evaluate_hex_weather(key).get("value") or {}).get("mud")):
        return {}, ""
    geography = state.get("mud_geography")
    if geography is None:
        nation = nationality_key(view.starting_nationality(key) or "")
        geography = "developed" if nation in MUD_DEVELOPED else "outside" if nation in MUD_OUTSIDE else None
    if geography == "developed":
        return {}, ""
    strip = bool(state.get("strip"))
    printed = [unit["airfield"]["capacity"] for unit in view.units.values()
               if unit.get("hex_key") == key and unit.get("airfield")]
    field_capacity = state.get("field_capacity", min(sum(printed), state["capacity"] - int(strip)))
    city = (view.map_definitions.get(key, {}).get("settlement") or {}).get("type")
    props = view.map_definitions.get(key, {})
    if not details_component_verified(props):
        city = None
    if "mud_field_sizes" in state:
        fields = state["mud_field_sizes"]
    else:
        fields = [3] * min(state.get("constructed_fields", 0), field_capacity // 3)
        if sum(fields) + sum(printed) <= field_capacity:
            fields.extend(printed)
        if remaining := field_capacity - sum(fields):
            fields.append(remaining)
    closed = muddy_runway_capacity(state["capacity"], city, fields, strip)
    if not closed:
        return {}, ""
    if geography is None:
        return {}, "Review whether this airbase is in the developed world before using it in mud."
    if staffed:
        from game.engineer_support import live_engineer_support
        from rules.engineer_support import CONSTRUCTION, MUD_AIRBASE_SUPPORT

        for row in live_engineer_support(view).values():
            if row["operation"] != MUD_AIRBASE_SUPPORT or tuple(row["site"]) != key or row["side"] != state["side"]:
                continue
            unit = view.units[row["engineers"][0]["unit_id"]]
            definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
            face = view.effective_unit_face(unit)
            kind = definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type")
            if (kind in CONSTRUCTION and definition.get("review_status") == "Verified" and not unit.get("entrained")
                    and view.campaign_unit_side(definition) == state["side"]):
                return {}, ""
    return closed, ""


def muddy_runway_issue(view, key, state, *, facility=None):
    closed, issue = muddy_runway_closure(view, key, state)
    if issue:
        return issue
    if not closed:
        return ""
    facility_closed = facility in closed and (facility != "airfield" or closed[facility] == state.get("field_capacity"))
    if facility_closed or state["capacity"] - available_airbase_hits(view, state) <= sum(closed.values()):
        return "Mud closes the selected runway. Assign a construction-capable engineer or use an open facility."
    return ""


def installed_air_qm_capacity(state):
    """R16a 4.B.3.b and 15.L.4.a.i, printed pp21, 123 / PDF pp23, 125."""
    return state["capacity"] if state and not state.get("removed") else 0


def available_engineered_air_capacity(view, key, state, supply_status=None):
    if state.get("removed"):
        return 0
    capacity = operational_air_capacity(state["capacity"], available_airbase_hits(view, state),
                                        "airstrip" if state.get("strip") else supply_status,
                                        water_only=state.get("water_only", False))
    closed, issue = muddy_runway_closure(view, key, state)
    if issue:
        return 0
    capacity = max(0, capacity - sum(closed.values()))
    if not state.get("strip") and not state.get("restricted_capacity"):
        return capacity
    definitions = view.load_unit_definitions_lookup()
    station = tuple(state.get("strip_station", key))
    if state.get("strip") and station != key:
        from game.sea_ice import sea_ice_conditions
        effects = view.evaluate_hex_weather(key).get("value") or {}
        props = view.map_definitions.get(key, {})
        if sea_ice_conditions(view).get(key) != "coastal" and not (
                "Lakes" in (props.get("terrain") or ()) and effects.get("frozen_tier", 0)):
            return max(0, capacity - 1)

    def engineer_at(unit, kinds):
        if unit.get("hex_key") != station or unit.get("entrained"):
            return False
        definition = definitions.get(unit["type_id"], {})
        face = view.effective_unit_face(unit)
        kind = definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type")
        return (kind in kinds and definition.get("review_status") == "Verified"
                and view.campaign_unit_side(definition) == state["side"])

    if state.get("strip") and not any(engineer_at(unit, ("Construction Engineer", "Combat Engineer"))
                                      for unit in strip_boundary_units(view, key)):
        capacity -= 1
    restricted = max(0, state.get("restricted_capacity", 0) - closed.get("airfield", 0))
    if state["side"] == "axis" and restricted and not any(
        engineer_at(unit, ("Airbase Engineer",)) for unit in view.units.values()
    ):
        capacity -= restricted
    return max(0, capacity)


def strip_boundary_units(view, site):
    """Reconstruct occupation at the latest phase where the strip must be maintained."""
    history = view.action_history
    units = dict(view.units)
    for entry in reversed(history["entries"][:history["cursor"]]):
        kind, row = entry["kind"], entry.get("payload")
        if kind == ENGINEERING_EVENT and row["operation"] == "build_airstrip" and tuple(row["site"]) == site:
            break
        if (kind == "turn_advance" and current_substep(row["before_turn"])["substep_id"]
                in ("movement_ground_and_air", "reaction_movement", "pursuit_movement")):
            return units.values()
        for change in counter_changes(entry):
            if change["before"] is None:
                units.pop(change["unit_id"], None)
            else:
                units[change["unit_id"]] = change["before"]
    return view.units.values()


def available_airbase_hits(view, state):
    if not state.get("engineering_repairs"):
        return state["hits"]
    from rules.rail import RailState
    history = view.action_history
    past = history["entries"][:history["cursor"]]
    timing = RailState(past, view.turn_state)
    pending = sum(not timing.ready(repair) for repair in state["engineering_repairs"])
    return min(state["capacity"] + 1, state["hits"] + pending)


def airbase_access_issue(view, key, side, *, landing=False, facility=None, water=False):
    state = recorded_airbase(view, key)
    if state is None and (view.evaluate_hex_weather(key).get("value") or {}).get("mud"):
        state = AirbaseOperations(view, key).initial()
        if state is None:
            props = view.map_definitions.get(key, {})
            city = (props.get("settlement") or {}).get("type")
            if details_component_verified(props) and (capacity := AIRPORT_CAPACITY.get(city)):
                state = {"side": side, "capacity": capacity, "hits": 0}
    window = view.movement_window()
    if state and state.get("removed"):
        return "The airbase was removed."
    # A newly recorded ownership change can predate the player's capture review.
    if state and state["side"] != side:
        return "Review the airbase capture before using the facility."
    if (state and state.get("capture_turn") == window[:2]
            and not (landing and (window[2] == "air_return" or commando_landing_allowed(view, key, side, state)))):
        return "A captured airbase first opens to its new owner in Air Return."
    if not water and (issue := muddy_runway_issue(view, key, state, facility=facility)):
        return issue
    if not water and state and (state.get("strip") or state.get("restricted_capacity")) and not available_engineered_air_capacity(view, key, state):
        return "The air works need an eligible engineer in place and usable capacity."
    if not landing and not water and not (state or {}).get("water_only") and airbase_launch_capacity(view, key, side) == 0:
        return "Damage, supply or an Air Quartermaster reservation has reduced the airbase launch capacity to zero."
    return ""


def airbase_launches(view, key, ready, *, including=()):
    from game.movement_sequence import reviewed_launches
    from rules.air_quartermaster import AIR_QM_FIGHTERS
    from rules.arctic_sorties import ARCTIC_TURNAROUND

    history = view.action_history
    windows = view.movement_window()[:2]
    wings = {row["unit_id"]: to_fraction(row["wings"]) for row in ready.get("aircraft", ())
             if not row.get("towed") and not row.get("port_floatplane")}
    spent = wings.keys() & set(including)
    for entry in history["entries"][:history["cursor"]]:
        if entry["kind"] not in ("air_supply", "air_transport", "air_transfer", "close_air_support", "airbase_strike",
                                  "infrastructure_strike", "airborne_drop", "strategic_strike", "combat_carpet_bombing", "naval_air_strike",
                                  ARCTIC_TURNAROUND, AIR_QM_FIGHTERS, "air_asw") or entry["payload"]["window"][:2] != windows:
            continue
        for change in counter_changes(entry):
            if change["unit_id"] == (entry["payload"].get("glider") or {}).get("unit_id"):
                continue
            before = change["before"] or {}
            if change["unit_id"] in wings and before.get("hex_key") == key and before.get("air_base"):
                spent.add(change["unit_id"])
    spent.update(wings.keys() & reviewed_launches(view))
    return sum(wings[uid] for uid in spent)


def verified_floatplane_port(view, key):
    from rules.opening_setup import PORT_BASING_CAPACITY

    props = view.map_definitions.get(key, {})
    port = props.get("port") or {}
    return bool(props.get("port_component_verification_source") and port.get("type") in PORT_BASING_CAPACITY
                and port.get("facilities") == "Present")


def tender_capacity(view, key, side):
    props = view.map_definitions.get(key, {})
    if not (terrain_component_verified(props) and props.get("surface") == "Mixed land/water"
            or props.get("port_component_verification_source") and (props.get("port") or {}).get("type")
            in ("Small Port", "General Port", "Large Port", "Great Port")):
        return Fraction()
    definitions = view.load_unit_definitions_lookup()
    count = 0
    for unit in view.units.values():
        if unit["hex_key"] != key or unit.get("naval_cargo"):
            continue
        definition = definitions.get(unit["type_id"], {})
        face = view.effective_unit_face(unit)
        if (definition.get("review_status") == "Verified" and definition.get("counter_category") == "Naval unit"
                and view.campaign_unit_side(definition, unit) == side
                and definition.get("naval", {}).get(face, {}).get("ship_type") == "DAV"):
            count += 1
    return Fraction(count, 2)


def floatplane_base(view, key, ratings, *, ordinary_base=True, incoming=None):
    """Return the basing issue and whether this aircraft uses a port's water instead of its runway."""
    code = (ratings.get("capacity_code") or "").strip().upper()
    state = recorded_airbase(view, key) or {}
    water_only = bool(state.get("water_only"))
    kind = (ratings.get("aircraft_type_code") or "").strip().upper()
    amphibian = "Q" in code
    if water_only and not (amphibian or "F" in code and kind.rsplit("/", 1)[-1] in ("A", "B", "T", "F")):
        return "This port-only floatplane base serves eligible Code F and Code Q aircraft.", False
    if not amphibian and "F" not in code:
        return "", False
    from game.sea_ice import frozen_lake, sea_ice_conditions
    from rules.sea_ice import FULL_ICE

    props = view.map_definitions.get(key, {})
    port = props.get("port") or {}
    port_water = (verified_floatplane_port(view, key) if water_only or not ordinary_base
                  else bool(props.get("port_component_verification_source") and port.get("type")))
    if amphibian:
        port_water = verified_floatplane_port(view, key)
    tender = state.get("water_tender")
    if tender:
        capacity = tender_capacity(view, key, state["side"])
        if not capacity:
            return "This floatplane base needs a friendly DAV present.", False
        if incoming is not None:
            definitions = view.load_unit_definitions_lookup()
            residents = [unit for unit in view.units.values() if unit.get("hex_key") == key and unit.get("air_base")
                         and unit["unit_id"] != incoming["unit_id"]]
            sizes = [aircraft_wing_size(definitions.get(unit["type_id"], {}), view.effective_unit_face(unit))
                     for unit in [incoming, *residents]]
            if any(size is None for size in sizes) or sum(sizes) > capacity:
                return "The DAV station has room for one reviewed squadron per tender.", False
        port_water = True
    if water_only and not port_water:
        return "Review the port's naval facility before using this floatplane base.", False
    partial_water = terrain_component_verified(props) and props.get("surface") == "Mixed land/water"
    frozen_water = sea_ice_conditions(view).get(key) in (*FULL_ICE, "coastal") or frozen_lake(view, key)
    if amphibian and not water_only and ordinary_base:
        weather = view.evaluate_hex_weather(key).get("value") or {}
        if state.get("strip") and (frozen_water or weather.get("temperature") == "F"):
            return "Code Q amphibians need an airport or airfield during Freezing weather (R16a 5.B.4.n).", False
        if state.get("strip") and not weather.get("temperature"):
            return "Review the current temperature before using this Airstrip with Code Q.", False
        return "", port_water and not frozen_water
    if kind in ("A", "B", "T", "F") and not (port_water or partial_water):
        return "Code F needs a reviewed partial sea or lake hex or an eligible port (R16a 5.B.4.f).", False
    if frozen_water:
        return "Aircraft cannot operate from frozen water (R16a 5.B.4.f, n).", False
    return "", port_water


class AirbaseOperations:
    def __init__(self, view, site):
        self.view, self.site = view, site

    def initial(self):
        view = self.view
        if state := recorded_airbase(view, self.site):
            return state
        history = view.action_history
        reviewed = next(({"side": row["side"], "capacity": row["capacity"], "hits": row["hits"]}
                     for entry in reversed(history["entries"][:history["cursor"]])
                     if entry["kind"] == "air_readiness" and tuple((row := entry["payload"])["site"]) == self.site), None)
        markers = [unit["airfield"] for unit in view.units.values() if unit["hex_key"] == self.site and unit.get("airfield")]
        if reviewed is None and markers:
            field = sum(marker["capacity"] for marker in markers)
            props = view.map_definitions.get(self.site, {})
            airport = AIRPORT_CAPACITY.get((props.get("settlement") or {}).get("type"), 0) if details_component_verified(props) else 0
            return {"side": markers[0]["side"], "capacity": field + airport, "hits": 0, "field_capacity": field}
        return reviewed

    def record(self, operation, *, capacity, amount, engineer_id=None, ruling, facility=None, escape_destination=None,
               escape_faces=None, assignments=None, mud_geography=None, mud_field_sizes=None):
        if operation == "commando_capture":
            return self.seize_with_commandos(ruling)
        view, site = self.view, self.site
        if view.history_blocked() or site not in view.hexes or not ruling.strip():
            raise ValueError("Select an airbase, finish the active map action and record the evidence.")
        if type(amount) is not int or amount < (0 if operation in ("register", "capture", "remove_airfields", "expire_strip",
                                                                  "review_basing", "review_mud") else 1):
            raise ValueError("Enter a whole, non-negative airbase condition or positive hit change.")
        window = view.movement_window()
        previous = self.initial()
        changes = []
        escapes = {}
        dispositions = {}
        side = phasing_side(view.turn_state)
        control, claim = view.assess_hex_occupation(site)
        owner = control or claim or view.hexes[site].get("owner_side")
        if owner not in ("axis", "allied"):
            raise ValueError("Review the hex's owner or controlling side first.")
        members = [unit for unit in view.units.values() if unit["hex_key"] == site]
        base_evidence = any((unit.get("airfield") or unit.get("air_base") or {}).get("kind") == "airbase" for unit in members)
        if previous is None and not base_evidence and operation != "register":
            raise ValueError("Register the initial capacity and condition of this airbase first.")
        if operation == "register":
            if previous is not None:
                raise ValueError("An airbase condition is already recorded here. Record damage, repair or capture.")
            after = {"side": owner, "capacity": capacity, "hits": amount}
            if facility in ("floatplane_port", "floatplane_tender"):
                if facility == "floatplane_tender" and not tender_capacity(view, site, owner):
                    raise ValueError("A DAV-supported floatplane station needs a friendly reviewed tender at its coastal site.")
                if facility == "floatplane_port" and not verified_floatplane_port(view, site):
                    raise ValueError("A port-only floatplane base needs a verified port with a confirmed naval facility.")
                after["water_only"] = True
                if facility == "floatplane_tender":
                    after["water_tender"] = True
            elif facility == "airfield":
                after["field_capacity"] = capacity
            elif facility == "airstrip":
                if capacity != 1:
                    raise ValueError("A reviewed airstrip has capacity one.")
                after.update(strip=True, strip_station=list(site))
        elif previous and previous.get("removed"):
            raise ValueError("Construct a new airfield or airstrip before using this removed base.")
        elif operation == "review_mud" and previous:
            if previous.get("water_only") or previous["side"] != owner or owner != side:
                raise ValueError("Review mud conditions at a friendly runway base during its owning turn.")
            if mud_geography not in ("developed", "outside"):
                raise ValueError("Review whether the site is in the developed world under R16a 3.A.8.d.iii.3.")
            after = {**previous, "mud_geography": mud_geography}
            if mud_field_sizes is not None:
                after["mud_field_sizes"] = list(mud_field_sizes)
                if "field_capacity" not in previous:
                    after["field_capacity"] = sum(mud_field_sizes)
            amount = 0
        elif operation == "review_basing" and previous:
            grounded = based_aircraft_losses(view, site, previous["side"])
            facilities = basing_facilities(previous)
            if (len(facilities) < 2 or not assignments or set(assignments) != {change["unit_id"] for change in grounded}
                    or any(value not in facilities for value in assignments.values())):
                raise ValueError("Assign every grounded aircraft to one of the reviewed facilities in this hex.")
            for change in grounded:
                uid, aircraft = change["unit_id"], change["before"]
                after_base = {**aircraft["air_base"], "facility": assignments[uid]}
                if after_base != aircraft["air_base"]:
                    changes.append({**change, "after": {**aircraft, "air_base": after_base}})
            if not changes:
                raise ValueError("These basing assignments are already recorded.")
            amount, after = 0, previous
        elif operation == "remove_airfields" and previous:
            if (window[2] not in ("initial_supply_and_events", "initial_administration", "initial_air_and_naval_coop", "pursuit_movement")
                    or owner != side or view.hexes[site].get("owner_side") != side):
                raise ValueError("Remove empty, friendly-owned airfields during the owner's Initial Phase or Pursuit.")
            if any(change["before"]["air_base"].get("facility") in (None, "airfield")
                   for change in based_aircraft_losses(view, site, side)):
                raise ValueError("The airfields must be empty. Review any aircraft assigned to another facility in this hex.")
            amount = previous.get("field_capacity", 0)
            after = remove_airbase_capacity(previous, field_capacity=amount)
        elif operation == "expire_strip" and previous:
            if window[2] != "initial_supply_and_events" or strip_has_engineer(view, site, previous):
                raise ValueError("An airstrip expires during Initial Supply when no friendly construction engineer is present.")
            after = remove_airbase_capacity(previous, strip=True)
            grounded = based_aircraft_losses(view, site, previous["side"])
            if not after.get("removed") and any(not change["before"]["air_base"].get("facility") for change in grounded):
                raise ValueError("Review which aircraft use the mixed airstrip before removing it.")
            changes = [change for change in grounded if after.get("removed")
                       or change["before"]["air_base"].get("facility") == "airstrip"]
        elif operation == "damage" and previous and not previous.get("water_only"):
            after = {**previous, "hits": previous["hits"] + amount}
        elif operation == "capture" and previous:
            if previous["side"] == owner:
                raise ValueError("Record opposing control or ownership before reviewing a capture.")
            after = (remove_airbase_capacity(previous, strip=True) if previous.get("strip") else
                     {**previous, "side": owner, "capture_turn": window[:2]})
            if previous.get("strip") and not after.get("removed"):
                after.update(side=owner, capture_turn=window[:2])
            from game.air_transfer import winter_air_issue
            from game.turn_handoff import airborne_before_return

            airborne = airborne_before_return(view)
            definitions = view.load_unit_definitions_lookup()
            for unit in members:
                if unit["unit_id"] in airborne:
                    continue
                base = unit.get("air_base") or {}
                if base.get("kind") != "airbase" or tuple(base.get("hex_key") or ()) != site:
                    continue
                definition = definitions.get(unit["type_id"], {})
                allegiance = view.campaign_unit_side(definition)
                if allegiance not in ("axis", "allied"):
                    raise ValueError("Review all based aircraft allegiances before capture.")
                if allegiance != owner:
                    uid = unit["unit_id"]
                    if previous.get("strip") and not after.get("removed") and not base.get("facility"):
                        raise ValueError("Review which aircraft use the mixed airstrip before resolving their capture.")
                    dispositions[uid] = ("EHT" if previous.get("strip") and
                                         (after.get("removed") or base.get("facility") == "airstrip") else "EFT")
                    escaped = None
                    if escape_destination is not None:
                        modifier = airbase_escape_modifier(definition.get("nationality") or "", view.turn_state["year"])
                        face = view.effective_unit_face(unit)
                        ratings = definition.get("aircraft", {}).get(face, {})
                        if (modifier is not None and not winter_air_issue(view, site, definition, face)
                                and not winter_air_issue(view, escape_destination, definition, face)
                                and not floatplane_base(view, site, ratings)[0]):
                            escaped, escapes[uid] = self.escape(unit, definition, allegiance,
                                                               escape_destination, modifier, (escape_faces or {}).get(uid))
                            if escaped:
                                escaped["stack_order"] += sum(change["after"] is not None for change in changes)
                    changes.append({"unit_id": uid, "before": unit, "after": escaped})
        elif operation == "repair" and previous:
            if owner != side or previous["side"] != side or window[2] not in ("initial_administration", "movement_ground_and_air"):
                raise ValueError("Repair needs a phasing-side airbase during Initial administration or Ground Movement.")
            from rules.soviet_rail import factory_engineer_assignment_issue

            if issue := factory_engineer_assignment_issue(view, engineer_id):
                raise ValueError(issue)
            engineer = view.units.get(engineer_id, {})
            definition = view.load_unit_definitions_lookup().get(engineer.get("type_id"), {})
            face = view.effective_unit_face(engineer)
            ground = definition.get("ground", {}).get(face, {})
            kind = ground.get("unit_type_override") or definition.get("unit_type")
            if (engineer.get("hex_key") != site or engineer.get("entrained") or view.overrun_movement_ended(engineer)
                    or view.campaign_unit_side(definition) != side or kind not in ("Construction Engineer", "Combat Engineer")):
                raise ValueError("Choose a friendly construction-capable engineer able to work at this airbase.")
            stacking = unit_stacking_points(definition, active_face=face)
            if stacking["status"] != "allowed" or not isinstance(stacking["value"], dict):
                raise ValueError("Review the engineer's stacking points.")
            points = to_fraction(stacking["value"]["sp"])
            movement_window = [*window[:2], "movement_ground_and_air"]
            prior = engineer.get("ground_movement", {})
            if prior.get("window") != movement_window:
                prior = {}
            allowance, mode = view.counter_movement_allowance(engineer)
            cost = amount / points
            spent = to_fraction(prior.get("spent", 0)) + cost
            if mode != "Tactical" or spent > allowance:
                raise ValueError("The engineer needs sufficient Tactical MPs to repair these hits.")
            updated = {**engineer, "ground_movement": {**prior, "window": movement_window, "mode": "Tactical", "spent": str(spent)}}
            changes.append({"unit_id": engineer_id, "before": engineer, "after": updated})
            after = {**previous, "hits": previous["hits"] - amount}
        else:
            raise ValueError("Select a supported airbase operation with a recorded condition.")
        if not after.get("removed"):
            operational_air_capacity(after["capacity"], after["hits"], water_only=after.get("water_only", False))
        descriptor = {"kind": "airbase", "hex_key": list(site), "id": on_map_location_id("airbase", site),
                      "name": view.mapped_hex_reference(site), "reference": view.mapped_hex_reference(site), "source": {
                          "file": "Campaign airbase review", "edition": "R16a", "printed_page": 21, "pdf_page": 23}}
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                   for change in changes if change["after"] is not None}
        disposition = ("EHT" if operation == "capture" and (previous or {}).get("strip") else "EFT")
        append_event(view.action_history, "airbase_operation", {
            "site": list(site), "window": window, "operation": operation, "amount": amount, "before_base": previous,
            "after_base": {**after, "base": (previous or {}).get("base", descriptor)}, "ruling": ruling.strip(),
            "counter_changes": deepcopy(changes),
            **({"loss_disposition": disposition} if operation in ("capture", "expire_strip") else {}),
            **({"aircraft_dispositions": dispositions} if dispositions else {}),
            **({"escape_reviews": escapes, "escape_year": view.turn_state["year"]} if escapes else {}),
        }, f"Airbase {operation} · {view.mapped_hex_reference(site)}")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()

    def commando_arrivals(self):
        from game.soviet_special_operations import special_forces

        view, site = self.view, self.site
        window, side = view.movement_window(), phasing_side(view.turn_state)
        if window[2] not in ("movement_ground_and_air", "pursuit_movement"):
            return
        definitions = view.load_unit_definitions_lookup()
        history = view.action_history
        entries = history["entries"][:history["cursor"]]
        stopped_here = {uid for uid, unit in view.units.items() if unit["hex_key"] == site}
        for entry in reversed(entries):
            if entry["kind"] not in ("move", "stack_move"):
                continue
            for change in counter_changes(entry):
                uid = change["unit_id"]
                unit, original = change["after"], change["before"]
                if (not unit or not original or uid not in stopped_here
                        or tuple(unit.get("hex_key") or ()) != site or tuple(original.get("hex_key") or ()) == site
                        or unit.get("ground_movement", {}).get("window") != window):
                    continue
                definition = definitions.get(unit["type_id"], {})
                if (definition.get("review_status") == "Verified" and definition.get("counter_category") == "Ground unit"
                        and view.campaign_unit_side(definition, unit) == side and special_forces(view, unit, definition)):
                    stopped_here.remove(uid)
                    yield {"unit_id": uid, "movement_action": entry["action_id"], "window": window, "side": side}

    def commando_entry(self, state=None):
        view = self.view
        side = phasing_side(view.turn_state)
        if state is None:
            state = recorded_airbase(view, self.site)
        if (view.movement_window()[2] != "movement_ground_and_air" or not state or not state.get("base")
                or state["side"] == side or state.get("strip") or state.get("removed") or state.get("water_only")
                or not basing_facilities(state) & {"airfield", "permanent"}
                or any(enemy_airbase_occupants(view, self.site, side))):
            return None
        return next(self.commando_arrivals(), None)

    def sabotage_options(self):
        """R16a 14.C.3.a, printed p102 / PDF p104."""
        from game.cas_defense import damaged_aircraft
        from rules.air_replacements import rebuild_step_cost

        view, site = self.view, self.site
        base = recorded_airbase(view, site)
        side = phasing_side(view.turn_state)
        if not base or base["side"] == side or base.get("removed") or base.get("water_only"):
            return {}, {}
        occupants = list(enemy_airbase_occupants(view, site, side))
        definitions = view.load_unit_definitions_lookup()
        targets = {}
        for uid in occupants:
            unit = view.units[uid]
            definition = definitions.get(unit["type_id"], {})
            if definition.get("review_status") != "Verified" or definition.get("counter_category") != "Air unit":
                return {}, {}
            assignment = unit.get("air_base") or {}
            face = view.effective_unit_face(unit)
            if (assignment.get("kind") != "airbase" or tuple(assignment.get("hex_key") or ()) != site
                    or view.campaign_unit_side(definition, unit) != base["side"] or aircraft_wing_size(definition, face) is None):
                continue
            try:
                if rebuild_step_cost(definition, face) == 1:
                    targets[uid] = damaged_aircraft(view, definition, unit, 1)
            except ValueError:
                continue
        if not targets:
            return {}, {}
        history = view.action_history
        window = view.movement_window()
        used = {row["commando"]["unit_id"] for entry in history["entries"][:history["cursor"]]
                if entry["kind"] == "airbase_operation" and (row := entry["payload"])["operation"] == "commando_sabotage"
                and row["window"] == window}
        agents = {}
        for arrival in self.commando_arrivals():
            uid = arrival["unit_id"]
            unit = view.units[uid]
            allowance, mode = view.counter_movement_allowance(unit)
            if (uid not in used and not unit.get("entrained") and not view.overrun_movement_ended(unit)
                    and mode in ("Tactical", "Pursuit", "Road Pursuit") and allowance - view.movement_points_spent(unit) >= 2):
                agents[uid] = arrival
        return agents, targets

    def sabotage_aircraft(self, agent_id, target_id, ruling, *, drm, manual_faces=None):
        view, site = self.view, self.site
        agents, targets = self.sabotage_options()
        if (view.history_blocked() or not ruling.strip() or type(drm) is not int
                or agent_id not in agents or target_id not in targets):
            raise ValueError("Choose a commando with 2 MPs left and an eligible grounded enemy aircraft without ground defenders.")
        agent, aircraft = view.units[agent_id], view.units[target_id]
        arrival = agents[agent_id]
        movement = {**view.committed_movement(agent), "spent": str(view.movement_points_spent(agent) + 2)}
        roll = view.dice_service.roll("1D10", purpose="Commando sabotage (R16a 14.C.3.a, C16 p11)", manual_faces=manual_faces)
        success = roll["value"] + drm >= 7
        changes = [{"unit_id": agent_id, "before": agent, "after": {**agent, "ground_movement": movement} if success else None}]
        if success:
            changes.append({"unit_id": target_id, "before": aircraft, "after": targets[target_id]})
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                   for change in changes if change["after"] is not None}
        base = recorded_airbase(view, site)
        append_event(view.action_history, "airbase_operation", {
            "operation": "commando_sabotage", "site": list(site), "window": arrival["window"], "amount": 2,
            "before_base": base, "after_base": base, "ruling": ruling.strip(), "counter_changes": deepcopy(changes),
            "commando": arrival, "target_id": target_id, "roll": roll, "drm": drm,
            "success": success, "loss_disposition": "EFT",
        }, f"Commando sabotage {'succeeded' if success else 'failed'} · {view.mapped_hex_reference(site)}")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()

    def seize_with_commandos(self, ruling):
        view, site = self.view, self.site
        base = recorded_airbase(view, site)
        seizure = self.commando_entry(base)
        if view.history_blocked() or not ruling.strip() or not seizure:
            raise ValueError("A friendly commando must enter a reviewed, unoccupied airfield or airport during Movement.")
        after = {**base, "side": seizure["side"], "capture_turn": seizure["window"][:2], "commando_seizure": seizure}
        append_event(view.action_history, "airbase_operation", {
            "operation": "commando_capture", "site": list(site), "window": seizure["window"], "amount": 0,
            "before_base": base, "after_base": after, "ruling": ruling.strip(), "counter_changes": [],
        }, f"Commandos seized {view.mapped_hex_reference(site)} airbase")
        view.stack_changed.emit()
        view.history_changed.emit()

    def escape(self, unit, definition, side, destination, modifier, manual_faces):
        from game.air_transfer import AirMission

        view = self.view
        mission = AirMission(view)
        base = mission.airbases().get(destination)
        if not base or destination == self.site or not mission.can_land(destination, side):
            raise ValueError("Choose a known, accessible friendly airbase for the escape attempt.")
        face = view.effective_unit_face(unit)
        ratings = definition.get("aircraft", {}).get(face, {})
        if issue := floatplane_base(view, destination, ratings, incoming=unit)[0]:
            raise ValueError(issue)
        reach = printed_air_range(ratings)
        distance = mission.flight_distances(self.site, (destination,), reach, (unit,)).get(destination)
        if not distance:
            raise ValueError(f"{unit['name']} cannot reach the selected escape airbase within printed range.")
        roll = view.dice_service.roll("1D10", purpose=f"{unit['name']} airbase escape", manual_faces=manual_faces)
        review = {"nation": definition["nationality"], "destination": list(destination), "distance": distance,
                  "range": str(reach), "modifier": modifier, "roll": roll}
        if roll["value"] + modifier < 7:
            return None, review
        order = max((resident["stack_order"] for resident in view.units.values() if resident["hex_key"] == destination), default=-1) + 1
        return {**unit, "hex_key": destination, "air_base": base, "stack_order": order,
                "air_escape_until": view.movement_window()[0] + 1}, review


def strip_has_engineer(view, site, state):
    if not state.get("strip"):
        return False
    station = tuple(state.get("strip_station", site))
    definitions = view.load_unit_definitions_lookup()
    for unit in view.units.values():
        if unit.get("hex_key") != station or unit.get("entrained"):
            continue
        definition = definitions.get(unit["type_id"], {})
        face = view.effective_unit_face(unit)
        kind = definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type")
        if (kind in ("Construction Engineer", "Combat Engineer") and definition.get("review_status") == "Verified"
                and view.campaign_unit_side(definition) == state["side"]):
            return True
    return False


def based_aircraft_losses(view, site, side):
    from game.turn_handoff import airborne_before_return

    airborne = airborne_before_return(view)
    definitions = view.load_unit_definitions_lookup()
    return [{"unit_id": uid, "before": unit, "after": None} for uid, unit in view.units.items()
            if unit["hex_key"] == site and uid not in airborne and (unit.get("air_base") or {}).get("kind") == "airbase"
            and tuple(unit["air_base"].get("hex_key") or ()) == site
            and view.campaign_unit_side(definitions.get(unit["type_id"], {})) == side]


def finish_unmaintained_airstrips(view):
    history = view.action_history
    sites = {tuple(entry["payload"]["site"]) for entry in history["entries"][:history["cursor"]]
             if entry["kind"] in ("airbase_operation", "airbase_strike", ENGINEERING_EVENT)
             and (entry["payload"].get("after_base") or {}).get("strip")}
    for site in sorted(sites):
        state = recorded_airbase(view, site)
        if state and state.get("strip") and not strip_has_engineer(view, site, state):
            AirbaseOperations(view, site).record("expire_strip", capacity=0, amount=0,
                                                 ruling="R16a 4.B.6.c · no friendly construction engineer remains.")
