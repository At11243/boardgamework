"""Continental terminal rail and site checks (R16a 4.D, 15.C.2 and 15.K.1)."""

from dataclasses import dataclass
from fractions import Fraction
import re

from .foundations import to_fraction
from .rail import RAIL_TYPES
from .rail_capacity import TERMINAL_TRANSIT
from .supply import continental_loc, loc_path

RAIL_CAPACITY = RAIL_TYPES
RMY_CITIES = {"Small City", "Major City", "Great City"}
TERMINAL_EMPLACEMENT = "terminal_emplacement"
TERMINAL_REPLACEMENT = "terminal_replacement"
QM_REPLACEMENT = "qm_replacement"
LOGISTICS_REPLACEMENTS = (TERMINAL_REPLACEMENT, QM_REPLACEMENT)
MOTORISED_QM_TYPES = {"Quarter Master", "Motorised Quarter Master"}
RIVER_QM_TYPE = "River Quarter Master"
QM_RETREAT_UNEMPLACEMENT = "quartermaster retreat to movement face"
QM_WEATHER_LOSSES = "german_qm_weather"
QM_WEATHER_PHASE = "initial_supply_and_events"
QM_EMPLACEMENT = "quartermaster_emplacement"
TERMINAL_QM_CARRIAGE = "terminal_qm_carriage"
TERMINAL_QM_RIVER = "terminal_qm_river"


def quartermaster_supply_exempt(definition, face):
    """Quartermasters need access to stock for distribution, with no individual supply requirement."""
    kind = (definition.get("ground") or {}).get(face, {}).get("unit_type_override") or definition.get("unit_type")
    return definition.get("review_status") == "Verified" and kind in MOTORISED_QM_TYPES | {RIVER_QM_TYPE, "Air Quarter Master"}


@dataclass(frozen=True)
class TerminalVerification:
    terminal_id: str | None
    rail_path: tuple
    report: str
    moving: bool = False
    site_eligible: bool = False
    bridge_msr_loss: Fraction | int | None = 0

    @property
    def operational(self):
        return self.terminal_id is not None and bool(self.rail_path)


def moving_rail_terminal(unit, game_turn):
    travel = unit.get("rail_travel") or {}
    return bool(not unit.get("terminal_transit") and unit.get("entrained") and travel.get("window", [0])[0] == game_turn
                and to_fraction(travel.get("load_sp") or 0) >= 10)


def terminal_origin_lost(entries, uid, state):
    from .resources import ownership_changes

    for entry in reversed(entries):
        if entry["kind"] == TERMINAL_TRANSIT:
            row = entry["payload"]
            if row["operation"] == "start" and row["counter_changes"][0]["unit_id"] == uid:
                break
        if any(list(change["key"]) == state["origin"] and change["after"] in ("axis", "allied")
               and change["after"] != state["side"] for change in ownership_changes(entry)):
            return True
    return False


def terminal_faces(definition):
    if definition.get("review_status") != "Verified" or definition.get("unit_type") != "Supply Terminal":
        return {}
    return {row.get("printed_rating", "").strip().upper(): face
            for face, row in definition.get("ground", {}).items()
            if face in ("front", "back") and isinstance(row.get("printed_rating"), str)
            and row["printed_rating"].strip().upper() in ("ST", "OP")}


def motorised_qm_faces(definition):
    if definition.get("review_status") != "Verified" or definition.get("back_appearance") != "Printed image":
        return {}
    ground = definition.get("ground") or {}
    for face, other in (("front", "back"), ("back", "front")):
        op, mobile = ground.get(face, {}), ground.get(other, {})
        if ((op.get("unit_type_override") or definition.get("unit_type")) in MOTORISED_QM_TYPES
                and (mobile.get("unit_type_override") or definition.get("unit_type")) in MOTORISED_QM_TYPES
                and (op.get("printed_rating") or "").strip().upper() == "OP"
                and str(mobile.get("movement")).strip().isdigit() and int(mobile["movement"]) > 0):
            return {"OP": face, "movement": other}
    return {}


def river_qm_faces(definition):
    if (definition.get("review_status") != "Verified" or definition.get("unit_type") != RIVER_QM_TYPE
            or definition.get("back_appearance") != "Printed image"):
        return {}
    ground = definition.get("ground") or {}
    for face, other in (("front", "back"), ("back", "front")):
        rating = (ground.get(other, {}).get("printed_rating") or "").strip().upper()
        if (ground.get(face, {}).get("printed_rating") or "").strip().upper() == "OP" and rating not in ("", "OP", "UNKNOWN", "N/A"):
            return {"OP": face, "movement": other}
    return {}


def river_qm_port_allowed(port, capacity=None, general_option=False):
    return port in ("Large Port", "Great Port") or (
        port == "General Port" and general_option and capacity is not None and 0 < capacity <= 10)


def printed_qm_capacities(ground):
    return {to_fraction(match[1]) for face in ground.values()
            if (match := re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*SP\s*", face.get("capacity") or "", re.I))}


def explicitly_unlimited_qm(ground):
    return any((face.get("capacity") or "").strip().casefold() == "unlimited" for face in ground.values())


def motorised_qm_rating(ground):
    ratings = printed_qm_capacities(ground)
    unlimited = explicitly_unlimited_qm(ground)
    if len(ratings) == 1 and not unlimited:
        return str(next(iter(ratings)))
    if not ratings and unlimited:
        return "unlimited"
    return None


def motorised_qm_size(rating):
    """Raw transport SP by capacity class (R16a 15.L.2.f)."""
    if rating == "unlimited":
        return Fraction(2)
    if isinstance(rating, str):
        printed = to_fraction(rating)
        if 5 <= printed <= 10:
            return Fraction(1)
        if 11 <= printed <= 25:
            return Fraction(3, 2)
    raise ValueError("Review an explicit unlimited rating or a printed 5–10 or 11–25 SP rating.")


def motorised_qm_replacement_cost(rating):
    """Armour SRP cost uses the same class amounts as transport size (R16a 15.L.2.b)."""
    return motorised_qm_size(rating)


def river_qm_hull_capacity(ground):
    limits = printed_qm_capacities(ground)
    if len(limits) == 1:
        return limits.pop()
    if not limits and explicitly_unlimited_qm(ground):
        # Provisional: two LP of transport capacity (15.L.3.c) at five SP each (15.S.2).
        return Fraction(10)
    return None


def terminal_carrier_capacity(capacity, *, river=False):
    """Fraction of one packed terminal, R16a 15.L.2.e and 15.L.3.c."""
    if capacity is None:
        return Fraction(1) if river else Fraction(1, 2)
    if 5 <= capacity <= 10:
        return Fraction(1, 3) if river else Fraction(1, 4)
    if 11 <= capacity <= 25:
        return Fraction(1, 2) if river else Fraction(1, 3)
    raise ValueError("The printed rating is outside the listed Supply Terminal carrier classes.")


def terminal_carrier_load(manifest, *, river=False):
    if (not isinstance(manifest, dict) or not manifest
            or any(not isinstance(uid, str) or not uid or capacity is not None and not isinstance(capacity, str)
                   for uid, capacity in manifest.items())):
        raise ValueError("Record the distinct Quartermasters and their rated carrier capacities.")
    return sum((terminal_carrier_capacity(to_fraction(value) if value is not None else None, river=river)
                for value in manifest.values()), Fraction())


def moving_terminal(unit, units, game_turn):
    if moving_rail_terminal(unit, game_turn):
        return True
    manifest = unit.get(TERMINAL_QM_CARRIAGE, {})
    river = unit.get(TERMINAL_QM_RIVER, False)
    return bool(manifest and terminal_carrier_load(manifest, river=river) >= (2 if river else 1) and all(
        (carrier := units.get(uid)) and carrier["hex_key"] == unit["hex_key"] and not carrier.get("entrained")
        for uid in manifest
    ))


def river_qm_damage(unit, capacity, hits):
    """R16a 15.L.3.e, printed p123 / PDF p125. Each hit removes one SP."""
    if capacity <= 0 or type(hits) is not int:
        raise ValueError("Review the River Quartermaster's printed capacity and damage.")
    prior = unit.get("river_qm_hits", 0)
    total = prior + hits
    if not 0 <= prior < capacity or total < 0:
        raise ValueError("River Quartermaster damage must stay within the recorded hull capacity.")
    if total >= capacity:
        return None
    after = dict(unit)
    if total:
        after["river_qm_hits"] = total
    else:
        after.pop("river_qm_hits", None)
    return after


def quartermaster_work(operation, state, face, faces, window):
    if operation == "complete" and isinstance(state, dict):
        role, started = state.get("from"), state.get("started")
        if role in ("OP", "movement") and type(started) is int and 1 <= started < window[0] and faces[role] == face:
            return None, faces["movement" if role == "OP" else "OP"]
    if state is None and operation in ("emplace", "pack"):
        role = "movement" if operation == "emplace" else "OP"
        if face == faces[role]:
            return {"started": window[0], "from": role}, face
    raise ValueError("Begin on the appropriate face and complete Quartermaster work after one full Game Turn.")


def quartermaster_movement_issue(unit, definition, face):
    river = river_qm_faces(definition)
    faces = river or motorised_qm_faces(definition)
    if faces and unit.get("active_face") == "unassigned":
        op_image = (unit.get("face_assignment") or definition).get(f"{faces['OP']}_image")
        if op_image and op_image == unit.get("image_path"):
            face = faces["OP"]
    if unit.get(QM_EMPLACEMENT) or (faces and faces["OP"] == face):
        rule = "15.L.3.d" if river else "15.L.2.h"
        return f"Finish packing the Quartermaster before moving it voluntarily ({rule})."
    return ""


def terminal_work(operation, state, face, faces, window):
    if operation == "pack" and (face == faces["OP"] or state):
        return None, faces["ST"]
    if operation == "start" and face == faces["ST"] and state is None:
        return {"started": window[0]}, face
    if operation == "complete" and face == faces["ST"] and state and window[0] > state["started"]:
        return None, faces["OP"]
    raise ValueError("Emplacement takes one full Game Turn. Begin on the ST face and complete during a later Initial Administration.")


def terminal_rail_path(source, terminal, links, *, high_only=False):
    """Use only high and limited low rail; roads cannot feed a terminal."""
    def rail_only(key):
        return ((end, stage, freezing) for end, stage, freezing in links(key)
                if stage == 0 or stage == 1 and not high_only)

    if source == terminal:
        return (source,) if any(rail_only(source)) else ()
    endpoints, previous = continental_loc(source, rail_only)
    return tuple(loc_path(endpoints[terminal], previous)) if terminal in endpoints else ()


def rmy_exit_count(terminal, links, is_yard):
    """Match distinct first hexsides to distinct reachable rail yards."""
    matches = {}
    visited = {terminal}
    for neighbor in links(terminal):
        pending = [neighbor]
        yards = set()
        seen = visited.copy()
        while pending:
            key = pending.pop()
            if key in seen:
                continue
            seen.add(key)
            if is_yard(key):
                yards.add(key)
            pending.extend(n for n in links(key) if n not in seen)
        matches[neighbor] = yards

    assigned = {}

    def claim(exit_hex, considered):
        for yard in matches[exit_hex] - considered:
            considered.add(yard)
            if yard not in assigned or claim(assigned[yard], considered):
                assigned[yard] = exit_hex
                return True
        return False

    return sum(claim(exit_hex, set()) for exit_hex in matches)
