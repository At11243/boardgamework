"""Continental terminal rail and site checks (R16a 4.D, 15.C.2 and 15.K.1)."""

from dataclasses import dataclass
from fractions import Fraction

from .foundations import to_fraction
from .rail import RAIL_TYPES
from .rail_capacity import TERMINAL_TRANSIT
from .supply import continental_loc, loc_path

RAIL_CAPACITY = RAIL_TYPES
RMY_CITIES = {"Small City", "Major City", "Great City"}
TERMINAL_EMPLACEMENT = "terminal_emplacement"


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
