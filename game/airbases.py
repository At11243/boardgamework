"""Campaign administration of ordinary on-map airbases (R16a 4.B.3–5)."""
from copy import deepcopy

from counters.counter_faces import face_pixmap
from game.action_history import append_event, counter_changes
from rules.air_operations import aircraft_wing_size, operational_air_capacity
from rules.foundations import to_fraction
from rules.opening_setup import on_map_location_id
from rules.turn_sequence import phasing_side, unit_stacking_points


def recorded_airbase(view, key):
    history = view.action_history
    return next((entry["payload"]["after_base"] for entry in reversed(history["entries"][:history["cursor"]])
                 if entry["kind"] in ("airbase_operation", "airbase_strike") and tuple(entry["payload"]["site"]) == key), None)


def airbase_access_issue(view, key, side, *, landing=False):
    state = recorded_airbase(view, key)
    window = view.movement_window()
    # A newly recorded ownership change can predate the player's capture review.
    if state and state["side"] != side:
        return "Review the airbase capture before using the facility."
    if state and state.get("capture_turn") == window[:2] and (not landing or window[2] != "air_return"):
        return "A captured airbase first opens to its new owner in Air Return."
    if state and not landing and state["hits"] >= state["capacity"]:
        return "Damage has reduced the airbase launch capacity to zero."
    return ""


def airbase_launches(view, key, ready):
    history = view.action_history
    windows = view.movement_window()[:2]
    wings = {row["unit_id"]: to_fraction(row["wings"]) for row in ready.get("aircraft", ())}
    spent = set()
    for entry in history["entries"][:history["cursor"]]:
        if entry["kind"] not in ("air_supply", "air_transport", "air_transfer", "close_air_support", "airbase_strike",
                                  "infrastructure_strike", "airborne_drop", "strategic_strike") or entry["payload"]["window"][:2] != windows:
            continue
        for change in counter_changes(entry):
            before = change["before"] or {}
            if change["unit_id"] in wings and before.get("hex_key") == key and before.get("air_base"):
                spent.add(change["unit_id"])
    return sum(wings[uid] for uid in spent)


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
            return {"side": markers[0]["side"], "capacity": sum(marker["capacity"] for marker in markers), "hits": 0}
        return reviewed

    def record(self, operation, *, capacity, amount, engineer_id=None, ruling):
        view, site = self.view, self.site
        if view.history_blocked() or site not in view.hexes or not ruling.strip():
            raise ValueError("Select an airbase, finish the active map action and record the evidence.")
        if type(amount) is not int or amount < (0 if operation in ("register", "capture") else 1):
            raise ValueError("Enter a whole, non-negative airbase condition or positive hit change.")
        window = view.movement_window()
        previous = self.initial()
        changes = []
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
        elif operation == "damage" and previous:
            after = {**previous, "hits": previous["hits"] + amount}
        elif operation == "capture" and previous:
            if previous["side"] == owner:
                raise ValueError("Record opposing control or ownership before reviewing a capture.")
            after = {**previous, "side": owner, "capture_turn": window[:2]}
            definitions = view.load_unit_definitions_lookup()
            for unit in members:
                base = unit.get("air_base") or {}
                if base.get("kind") != "airbase" or tuple(base.get("hex_key") or ()) != site:
                    continue
                allegiance = view.campaign_unit_side(definitions.get(unit["type_id"], {}))
                if allegiance not in ("axis", "allied"):
                    raise ValueError("Review all based aircraft allegiances before capture.")
                if allegiance != owner:
                    changes.append({"unit_id": unit["unit_id"], "before": unit, "after": None})
        elif operation == "repair" and previous:
            if owner != side or previous["side"] != side or window[2] not in ("initial_administration", "movement_ground_and_air"):
                raise ValueError("Repair needs a phasing-side airbase during Initial administration or Ground Movement.")
            engineer = view.units.get(engineer_id, {})
            definition = view.load_unit_definitions_lookup().get(engineer.get("type_id"), {})
            face = view.effective_unit_face(engineer)
            ground = definition.get("ground", {}).get(face, {})
            kind = ground.get("unit_type_override") or definition.get("unit_type")
            if (engineer.get("hex_key") != site or engineer.get("entrained") or view.overrun_movement_ended(engineer)
                    or view.campaign_unit_side(definition) != side or kind != "Construction Engineer"):
                raise ValueError("Choose a friendly Construction Engineer able to work at this airbase.")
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
        operational_air_capacity(after["capacity"], after["hits"])
        descriptor = {"kind": "airbase", "hex_key": list(site), "id": on_map_location_id("airbase", site),
                      "name": view.mapped_hex_reference(site), "reference": view.mapped_hex_reference(site), "source": {
                          "file": "Campaign airbase review", "edition": "R16a", "printed_page": 21, "pdf_page": 23}}
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                   for change in changes if change["after"] is not None}
        append_event(view.action_history, "airbase_operation", {
            "site": list(site), "window": window, "operation": operation, "amount": amount, "before_base": previous,
            "after_base": {**after, "base": (previous or {}).get("base", descriptor)}, "ruling": ruling.strip(),
            "counter_changes": deepcopy(changes),
        }, f"Airbase {operation} · {view.mapped_hex_reference(site)}")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.stack_changed.emit()
        view.history_changed.emit()
