"""Continental terminal rail and site checks (R16a 4.D, 15.C.2 and 15.K.1)."""

from dataclasses import dataclass

from .supply import continental_loc, loc_path

RAIL_CAPACITY = {
    "High Capacity Railway": (0, "standard"),
    "Low Capacity Railway": (1, "standard"),
    "Broad Gauge High Cap RR": (0, "broad"),
    "Broad Gauge Low Cap RR": (1, "broad"),
}
RMY_CITIES = {"Small City", "Major City", "Great City"}


@dataclass(frozen=True)
class TerminalVerification:
    terminal_id: str | None
    rail_path: tuple
    report: str

    @property
    def operational(self):
        return self.terminal_id is not None and bool(self.rail_path)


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
