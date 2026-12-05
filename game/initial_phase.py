"""Campaign Initial Phase findings and Naval Cooperation assignments."""

from game.action_history import append_event
from game.airbases import airbase_access_issue
from game.air_readiness import AirReadiness
from game.naval_task_groups import NavalTaskGroups
from rules.air_operations import aircraft_wing_size, dedicated_interceptor
from rules.carrier_air import cap_orders
from rules.foundations import to_fraction
from rules.initial_phase import (INITIAL_AIR, INITIAL_SUPPLY, NAVAL_AIR_ASSIGNMENT,
                                 convoy_protection_points, naval_air_codes, validate_naval_air_assignment)


def initial_supply_pending(view):
    definitions = view.load_unit_definitions_lookup()
    return [unit["name"] for unit in view.units.values()
            if unit["hex_key"] is not None
            and (definition := definitions.get(unit["type_id"], {})).get("counter_category") == "Ground unit"
            and definition.get("review_status") == "Verified"
            and view.campaign_unit_side(definition) in ("axis", "allied")
            and not view.quartermaster_supply_exempt(unit, definition)
            and view.ground_supply_status(unit) is None]


def initial_airbases(view):
    definitions = view.load_unit_definitions_lookup()
    bases = set()
    for unit in view.units.values():
        site = unit["hex_key"]
        base = unit.get("air_base") or {}
        side = view.campaign_unit_side(definitions.get(unit["type_id"], {}))
        if (site in view.hexes and side in ("axis", "allied") and base.get("kind") == "airbase"
                and tuple(base.get("hex_key") or ()) == site and view.hexes[site].get("owner_side") == side):
            bases.add((site, side))
    return sorted((site, side) for site, side in bases if not airbase_access_issue(view, site, side))


def initial_pending(view, phase):
    if phase == INITIAL_SUPPLY:
        return initial_supply_pending(view)
    if phase == INITIAL_AIR:
        history = view.action_history
        today = view.movement_window()[:2]
        reviews = {(tuple(row["site"]), row["side"]): row for entry in history["entries"][:history["cursor"]]
                   if entry["kind"] == "air_readiness" and (row := entry["payload"])["player_turn"] == today}
        pending = [f"{side.title()} at {view.mapped_hex_reference(site)}" for site, side in initial_airbases(view)
                   if (site, side) not in reviews]
        for uid, row in naval_air_assignments(view).items():
            unit = view.units.get(uid)
            if not unit or row["role"] not in ("cooperation", "area_spotting"):
                continue
            ready = reviews.get((unit["hex_key"], row["side"]), {}).get("aircraft", ())
            if not any(item["unit_id"] == uid for item in ready):
                pending.append(f"{unit['name']} (revise availability or release the assignment)")
        return pending
    return []


def naval_air_assignments(view):
    """Return current effective commitments through the Air Return window."""
    window = view.movement_window()
    if window[2] == "end_player_turn":
        return {}
    history = view.action_history
    return {row["unit_id"]: row for entry in history["entries"][:history["cursor"]]
            if entry["kind"] == NAVAL_AIR_ASSIGNMENT and ((row := entry["payload"])["window"][:2] == window[:2]
                or row["role"] == "convoy_protection" and row["window"][0] == window[0])}


def naval_air_status(view):
    rows = [row for uid, row in naval_air_assignments(view).items()
            if uid in view.units and row["role"] != "ordinary"]
    if not rows:
        return []
    zones = NavalTaskGroups(view).states() if any(row["carrier"] for row in rows) else {}
    history = view.action_history
    flying = cap_orders(history["entries"][:history["cursor"]], view.movement_window()[:2])
    labels = []
    for row in rows:
        unit = view.units[row["unit_id"]]
        detail = row["range_band"] or ""
        if row["carrier"]:
            carrier = view.units.get(row["carrier"], {})
            group = zones.get(carrier.get("naval_task_group"), {})
            detail = group.get("zone") if group and not group.get("port") else "Ship unavailable at sea"
            if row["role"] == "cap" and row["unit_id"] not in flying:
                detail = "Patrol ended"
        role = "CAP" if row["role"] == "cap" else row["role"].replace("_", " ").title()
        label = f"{row['side'].title()} · {unit['name']} · {role}"
        labels.append(f"{label} · {detail}" if detail else label)
    return labels


def naval_air_role(view, unit, definition, face, *, assignments=None):
    rows = naval_air_assignments(view) if assignments is None else assignments
    ratings = definition.get("aircraft", {}).get(face, {})
    if dedicated_interceptor(ratings):
        return "cap" if rows.get(unit["unit_id"], {}).get("role") == "cap" else "ordinary"
    if assignment := rows.get(unit["unit_id"]):
        return assignment["role"]
    base = unit.get("air_base") or {}
    if (base.get("kind") == "airbase" and tuple(base.get("hex_key") or ()) == unit["hex_key"] and naval_air_codes(ratings)
            and view.movement_window()[2] != "end_player_turn"):
        return "cooperation"
    return "ordinary"


class NavalAirAssignments:
    def __init__(self, view):
        self.view = view

    def ships(self, *, include_port=False):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        groups = NavalTaskGroups(view)
        available = {}
        for group_id, group in groups.states().items():
            if (group.get("port") or not group.get("zone")) and not include_port:
                continue
            side = groups.group_side(group_id)
            for uid in group["members"]:
                ship = view.units.get(uid)
                definition = definitions.get(ship["type_id"], {}) if ship else {}
                if definition.get("review_status") != "Verified" or definition.get("counter_category") != "Naval unit":
                    continue
                ratings = definition.get("naval", {}).get(view.effective_unit_face(ship), {})
                carrier = ratings.get("ship_type") in ("CV", "CVL", "CVE", "CVLS", "CVES")
                available[uid] = (side, ship, group.get("zone") or None, carrier)
        return available

    def record(self, uid, role, *, ruling, range_band=None, carrier=None):
        from rules.carrier_air import deck_mission_type, eligible_deck_aircraft

        view = self.view
        window = view.movement_window()
        if not view.board_records or view.history_blocked() or window[2] != INITIAL_AIR:
            raise ValueError("Assign aircraft during Initial Phase Air Pool Balancing on either side.")
        unit = view.units.get(uid)
        definitions = view.load_unit_definitions_lookup()
        definition = definitions.get(unit["type_id"], {}) if unit else {}
        side = view.campaign_unit_side(definition)
        if (not unit or unit["hex_key"] is None and not (unit.get("naval_air_home") and role in ("cap", "ordinary", "convoy_protection"))
                or definition.get("review_status") != "Verified"
                or definition.get("counter_category") != "Air unit" or side not in ("axis", "allied")
                or view.campaign_control_issue(definition)):
            raise ValueError("Select a deployed, verified aircraft controlled by a belligerent side.")
        face = view.effective_unit_face(unit)
        ratings = definition.get("aircraft", {}).get(face, {})
        size = aircraft_wing_size(definition, face)
        kind = (ratings.get("aircraft_type_code") or "").strip().upper()
        if not kind or kind in ("N/A", "UNKNOWN", "G") or not size:
            raise ValueError("Review the aircraft’s type and active wing strength before assigning it.")
        interceptor = dedicated_interceptor(ratings)
        if interceptor and role not in ("ordinary", "cap"):
            raise ValueError("Code I aircraft may fly only Interception and Transfer (R16a 5.B.4.h).")
        prior = naval_air_assignments(view).get(uid, {})
        if prior.get("role") == "convoy_protection":
            raise ValueError("The aircraft is committed to convoy protection until the next Game Turn.")
        zone = None
        site = unit["hex_key"]
        protection = {}
        if role == "convoy_protection":
            ship = self.ships(include_port=True).get(carrier)
            vessel = ship[1] if ship else {}
            vessel_face = definitions.get(vessel.get("type_id"), {}).get("naval", {}).get(view.effective_unit_face(vessel), {}) if vessel else {}
            ready = unit.get("deck_ready") or {}
            code = (ratings.get("capacity_code") or "").strip().upper()
            if (not ship or ship[0] != side or vessel_face.get("ship_type") != "CVE" or unit.get("naval_air_home") != carrier
                    or unit.get("mission") or unit.get("deck_transport") or unit.get("air_base")
                    or ready.get("ship") != carrier or ready.get("player_turn") != window[:2]
                    or to_fraction(ready.get("wings")) != size):
                raise ValueError("Review an available A or B aircraft operating aboard this friendly CVE.")
            profile = {"type": kind, "codes": code, "wings": str(size)}
            convoy_protection_points(profile)
            protection = {"protection": profile}
            zone = ship[2]
        elif role in ("cap", "gunnery_spotting"):
            ship = self.ships().get(carrier)
            if not ship or ship[0] != side or role != "cap" and ship[1]["hex_key"] != site:
                raise ValueError("Confirm the aircraft is aboard a reviewed friendly ship at sea in its current hex.")
            code = (ratings.get("capacity_code") or "").strip().upper()
            if role == "cap":
                vessel = ship[1]
                vessel_face = definitions[vessel["type_id"]]["naval"][view.effective_unit_face(vessel)]
                ready = unit.get("deck_ready") or {}
                marker = not unit.get("naval_air_home") and not unit.get("air_base") and site == vessel["hex_key"]
                if not ship[3] or not deck_mission_type(kind, "cap"):
                    raise ValueError("CAP requires a carrier-based Type F aircraft (R16a 8.K.4.e).")
                if not marker and (unit.get("naval_air_home") != carrier or unit.get("air_base") or unit.get("deck_transport")
                        or vessel.get("naval_port_work") or vessel.get("naval_emergency_required")
                        or not eligible_deck_aircraft(vessel_face["ship_type"], kind, code)
                        or ready.get("ship") != carrier or ready.get("player_turn") != window[:2]
                        or to_fraction(ready.get("wings")) != size):
                    raise ValueError("CAP requires a ready carrier-capable fighter embarked on the selected operating carrier.")
            if role == "gunnery_spotting" and (code in ("N/A", "UNKNOWN") or not set(code) & set("CF")):
                raise ValueError("Gunnery Spotting requires reviewed ship-borne Code C or Code F (R16a 13.Q).")
            zone = ship[2]
        else:
            base = unit.get("air_base") or {}
            ashore = base.get("kind") == "airbase" and tuple(base.get("hex_key") or ()) == site
            if not ashore and not (role == "ordinary" and prior.get("carrier")):
                raise ValueError("Select aircraft at their ordinary on-map airbase for a shore assignment.")
            if role == "ordinary" and ashore and not interceptor and naval_air_codes(ratings):
                raise ValueError("Shore-based Codes A, M, O, S and V are automatically assigned to Naval Cooperation (R16a 8.K.2).")
            readiness = AirReadiness(view, site).saved(side) or {}
            if role != "ordinary" and not any(item["unit_id"] == uid and to_fraction(item["wings"]) == size
                                              for item in readiness.get("aircraft", ())):
                raise ValueError("Record this aircraft as available in Airbase Readiness first.")
        row = validate_naval_air_assignment({"window": window, "unit_id": uid, "side": side, "role": role,
                                             "carrier": carrier, "zone": zone, "range_band": range_band,
                                             "ruling": ruling.strip(), **protection})
        append_event(view.action_history, NAVAL_AIR_ASSIGNMENT, row,
                     f"{unit['name']} · {role.replace('_', ' ').title()}")
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
