"""Direct Continental MSR from a player-confirmed LOC hex.

R16a 15.C.2.a/15.C.3.c, printed pp114–115 / PDF pp116–117.
Step costs: 15.G.3, printed p118 / PDF p120 and C16 p14.
"""
from fractions import Fraction
from collections import deque
from dataclasses import dataclass
from heapq import heappop, heappush

from rules.foundations import to_fraction
from rules.movement import resolve_terrain_tec_key


LIMIT = Fraction(6)


@dataclass(frozen=True)
class ContinentalSupplyTrace:
    report: str
    found: bool = False
    blocked: bool = False
    los_path: tuple = ()
    path: tuple = ()
    cost: Fraction | None = None
    status: str = "General"
    profile_use: dict | None = None
    review_only: bool = False
    rail_path: tuple = ()
    distribution: dict | None = None
    rail_networks: tuple = ()
    ferry_service: str | None = None
    loc_path: tuple = ()
    air_qm_legs: dict | None = None


# C16 p14, MSR Chart. The Severe + Freezing reduction follows the worked
# Continental HQ example in R16a 15.C.2.a (printed p115 / PDF p117).
CONTINENTAL_MSR = {
    "germany": (6, 6, 5), "italy": (6, 4, 2), "finland": (6, 5, 4),
    "soviet union": (4, 5, 6), "united kingdom": (6, 8, 8),
}


def continental_hq_limit(nation, year, weather, temperature):
    if year not in (1941, 1942, 1943) or weather not in ("G", "P", "S") or temperature not in ("F", "C", "W", "H"):
        return None
    values = CONTINENTAL_MSR.get(nation, (4, 4, 4))
    limit = Fraction(values[year - 1941])
    return limit / 2 if weather == "S" and temperature == "F" else limit


LOC_LINK_STAGE = {
    "High Capacity Railway": 0, "Broad Gauge High Cap RR": 0,
    "Low Capacity Railway": 1, "Broad Gauge Low Cap RR": 1,
    "Tarmac Road": 2, "Metalled Road": 2, "Gravel Road": 2,
}
METALLED = {"Tarmac Road", "Metalled Road", "Low Capacity Railway", "High Capacity Railway",
            "Broad Gauge Low Cap RR", "Broad Gauge High Cap RR"}
COSTS = {"G": (1, Fraction(3, 2), 3, 2),
         "P": (Fraction(3, 2), Fraction(9, 4), Fraction(9, 2), 3),
         "S": (2, 3, 6, 4)}

MARKER_LIMITS = {"E": 2, "U": 3}
SUPPLY_FINDINGS = {"Overextended": "E", "Isolated": "U"}
MARKER_COLOURS = {"axis": "red", "allied": "blue"}
COLLAPSE_THRESHOLDS = {"U2": 7, "U3": 3}
COLLAPSE_CITY_MODIFIERS = {"none": 0, "captured": -2, "since_sep_1939": -4}


@dataclass(frozen=True)
class CollapseContext:
    status: str
    prior_rolls: int
    city: str | None
    freezing: bool | None
    city_evidence: str
    weather_evidence: str
    aircraft: bool = False


def validate_collapse_check(check):
    window = check.get("player_turn") if isinstance(check, dict) else None
    if (not isinstance(window, list) or len(window) != 2
            or type(window[0]) is not int or window[0] < 1
            or type(window[1]) is not int or window[1] not in (0, 1)
            or type(check.get("u3_rolls")) is not int or check["u3_rolls"] < 0):
        raise ValueError("Invalid counter collapse check.")
    return check


def collapse_modifiers(status, u3_rolls, city, freezing, *, aircraft=False):
    """Return threshold and individual DRMs under R16a 15.I.1.b–c (p119 / PDF p121)."""
    if (status not in COLLAPSE_THRESHOLDS or aircraft and status != "U3"
            or city not in COLLAPSE_CITY_MODIFIERS):
        raise ValueError("Collapse needs U2 or U3 and a confirmed city condition.")
    city_drm = COLLAPSE_CITY_MODIFIERS[city]
    if ((type(freezing) is not bool and not (freezing is None and city_drm == -4))
            or type(u3_rolls) is not int or u3_rolls < 0):
        raise ValueError("Collapse needs confirmed weather and a valid count of prior rolls.")
    return (7 if aircraft else COLLAPSE_THRESHOLDS[status]), {
        "city": city_drm,
        "freezing": 2 if freezing and city_drm != -4 else 0,
        "extended_u3": u3_rolls if status == "U3" else 0,
    }


def pending_collapse(unit, player_turn):
    assessment = unit.get("ground_supply", {})
    check = unit.get("collapse_check", {})
    status = assessment.get("status")
    statuses = ("U3",) if assessment.get("aircraft") else COLLAPSE_THRESHOLDS
    if (assessment.get("player_turn") == player_turn and status in statuses
            and check.get("player_turn") != player_turn):
        return status, check.get("u3_rolls", 0) if status == "U3" else 0
    return None


def supplied_ground_aa(printed, status):
    """Apply the ground AA factor table in R16a 15.I.1."""
    rating = max(0, to_fraction(printed))
    if status == "U3":
        return Fraction(0)
    return rating / 2 if status in ("E2", "U2") else rating


def validate_supply_marker(marker):
    """Validate the campaign instance fields used by R16a 6.3.a.i and 15.H."""
    if (not isinstance(marker, dict) or marker.get("kind") not in tuple(MARKER_LIMITS)
            or marker.get("phase_side") not in tuple(MARKER_COLOURS)):
        raise ValueError("Invalid E/U supply marker.")
    start, age, level = (marker.get(key) for key in ("onset_game_turn", "aged_through", "initial_level"))
    if (type(start) is not int or type(age) is not int or type(level) is not int
            or not 1 <= start <= age or not 1 <= level <= 3):
        raise ValueError("Invalid E/U supply marker age.")
    return marker


def supply_marker_status(marker):
    kind = marker["kind"]
    age = marker["initial_level"] + marker["aged_through"] - marker["onset_game_turn"]
    return f"{kind}{min(age, MARKER_LIMITS[kind])}"


def assess_supply_marker(marker, finding, turn, *, legacy_status=None):
    """Apply an Initial Phase finding under R16a 6.3.a.i and 15.G–H.

    The phase colour follows the side whose Initial Phase placed the marker.
    The uncapped age survives E/U conversions, including extended time at E2.
    """
    kind = SUPPLY_FINDINGS.get(finding)
    if kind is None:
        raise ValueError("Choose Overextended or Isolated.")
    game_turn = turn["game_turn"]
    started_sides = turn["side_order"][:turn["player_turn_index"] + 1]
    if marker is None:
        # Old saves recorded only the grade. Keep that grade as the starting
        # age, and anchor future increments to the current Initial Phase.
        grade = int(legacy_status[1]) if legacy_status in GROUND_SUPPLY_EFFECTS else 1
        return {"kind": kind, "phase_side": started_sides[-1], "onset_game_turn": game_turn,
                "aged_through": game_turn, "initial_level": grade}
    marker = validate_supply_marker(marker)
    eligible = game_turn if marker["phase_side"] in started_sides else game_turn - 1
    return {**marker, "kind": kind, "aged_through": max(marker["aged_through"], eligible)}


# R16a 15.I.1, printed p119 / PDF p121. A zero MP factor at U2
# represents the separately permitted one-hex move in the Movement Phase.
GROUND_SUPPLY_EFFECTS = {
    "E1": (Fraction(1, 2), "Reduced"),
    "E2": (Fraction(1, 2), "None"),
    "U1": (Fraction(1, 2), "Reduced"),
    "U2": (Fraction(0), "None"),
    "U3": (Fraction(0), "None"),
}


def ground_supply_effects(status):
    """Return the normal movement factor and highest projected ZOI."""
    return GROUND_SUPPLY_EFFECTS.get(status, (Fraction(1), "Full"))


def msr_step_cost(terrain, weather, temperature, hexside, links, *, passing_zoi="None", bridged=None, frozen_tier=0,
                  hex_properties=None, flooding=False, flooded_river=False, arctic=False):
    """Return (exact cost, reason). A missing cost requires a player ruling."""
    if weather not in COSTS or temperature not in ("F", "C", "W", "H"):
        return None, "Weather or temperature is unavailable."
    if not hexside or any(hexside.get(field) in (None, "Unknown")
                          for field in ("waterway", "escarpment", "high_mountain")):
        return None, "Hexside obstacles are unverified."
    if hexside.get("high_mountain") == "Present":
        return None, "High Mountain crossing requires a manual ruling."
    if hexside.get("coastal_cliff") == "Present":
        return None, "A coastal cliff is outside the supported supply crossing."
    if links is None:
        return None, "Transport review is incomplete."
    waterway = hexside.get("waterway")
    relief = hexside.get("relief")
    minor = waterway in ("Minor River", "Wadi", "Canal") or hexside.get("escarpment") == "Present"
    major = waterway in ("Major River", "Narrow Strait") or relief in ("Mountain", "Wooded Mountain")
    if waterway not in ("None", "Absent", "Minor River", "Major River", "Wadi", "Canal", "Narrow Strait"):
        return None, "Crossing type is outside the MSR chart."
    if waterway == "Narrow Strait" and bridged is not True:
        return None, "A narrow strait requires a verified bridge or ferry."
    if (minor or major) and bridged is None and set(links) - {"Track"}:
        return None, "Bridge condition needs review."
    if hex_properties is None:
        tile = resolve_terrain_tec_key(terrain, frozen_tier=frozen_tier)
    else:
        from .movement import resolve_hex_terrain

        tile = resolve_hex_terrain(hex_properties, frozen_tier=frozen_tier)
    if tile:
        if tile in ("Glacier", "Salt Lake", "Unfrozen Sea/Lake", "High Mtn/Lava Flow"):
            return None, "Terrain is prohibited or needs a scenario exception."
        if tile in ("Clear", "Frozen Lake"):
            column = 0
        elif tile in ("Steppe", "Desert"):
            column = 1
        elif "Mountain" in tile or "Mountains" in tile or "Swamp" in tile:
            column = 2
        else:
            column = 3
    elif terrain == ["Jungle"]:
        column = 2
    else:
        return None, "Terrain is unresolved for the MSR chart."
    if METALLED.intersection(links):
        cost = 2 if weather == "S" and temperature == "F" else 1
    elif ("Gravel Road" in links and weather in ("G", "P")) or ("Track" in links and weather == "G"):
        cost = 2 if column == 2 and (weather == "P" or "Gravel Road" not in links) else 1
    else:
        cost = COSTS[weather][column]
        # R16a 3.B.4, printed p16 / PDF p18, doubles the terrain cost of an Arctic MSR.
        if arctic and not (tile in ("Clear", "Steppe") and weather == "G" and temperature == "F"):
            cost *= 2
    if not bridged:
        crossing = 3 if major else 2 if minor else 0
        cost += crossing * {"G": 1, "P": Fraction(3, 2), "S": 2}[weather]
    # R16a 3.A.8.c.iv.4, printed p15 / PDF p17. Flood costs precede the EZOI multiplier.
    if "Tarmac Road" not in links:
        if flooding and tile and "Swamp" in tile:
            cost += 1
        if flooded_river and waterway in ("Minor River", "Major River"):
            cost += 1
    if passing_zoi not in ("None", "Full", "Reduced"):
        return None, "Enemy ZOI is unknown."
    multiplier = {"None": 1, "Full": 2, "Reduced": Fraction(3, 2)}[passing_zoi]
    return Fraction(cost) * multiplier, ""


def continental_loc(origin, links):
    """Return reachable points and paths for the friendly no-terminal LOC.

    links(key) yields (neighbor, stage, freezing) for usable links.
    High rail precedes low rail, which precedes road. A freezing limited
    link consumes twice its normal distance budget.
    """
    start = (origin, 0, 0, 0)
    pending = deque([start])
    previous = {start: None}
    endpoints = {}
    best = {}
    while pending:
        state = pending.popleft()
        key, stage, low, road = state
        if any(a <= low and b <= road for a, b in best.get((key, stage), ())):
            continue
        best.setdefault((key, stage), []).append((low, road))
        endpoints.setdefault(key, state)
        for neighbor, next_stage, freezing in links(key):
            if next_stage < stage:
                continue
            distance = 2 if freezing else 1
            used_low = low + (distance if next_stage == 1 else 0)
            used_road = road + (distance if next_stage == 2 else 0)
            candidate = (neighbor, next_stage, used_low, used_road)
            if used_low <= 20 and used_road <= 10 and used_low + 2 * used_road <= 40 and candidate not in previous:
                previous[candidate] = state
                pending.append(candidate)
    return endpoints, previous


def loc_path(endpoint, previous):
    path = []
    while endpoint is not None:
        path.append(endpoint[0])
        endpoint = previous[endpoint]
    return path[::-1]


def trace_overland_los(origin, target, neighbors, can_cross):
    """Return a confirmed overland LOS without an MSR distance limit (15.A.30)."""
    frontier = deque([origin])
    previous = {origin: None}
    while frontier:
        key = frontier.popleft()
        if key == target:
            path = []
            while key is not None:
                path.append(key)
                key = previous[key]
            return path[::-1]
        for neighbor, side in neighbors(key):
            if neighbor not in previous and can_cross(key, neighbor, side):
                previous[neighbor] = key
                frontier.append(neighbor)
    return None


def rsr_step_cost(stage, temperature):
    """C16 p14 limited RSR budget, with the live EZOI gate from 15.G.3.f applied separately."""
    if stage not in (0, 1) or temperature not in ("F", "C", "W", "H"):
        return None
    return Fraction(1 + stage) * (2 if temperature == "F" else 1)


def rsr_zoi_permission(level, friendly_sp):
    if level in ("None", "Unknown"):
        return "allowed" if level == "None" else "pending"
    return "allowed" if (friendly_sp >= 1 if level == "Full" else friendly_sp > 0) else "blocked"


def trace_direct_msr(origin, target, neighbors, step, *, origins=None, limit=LIMIT):
    """Find an explained least-cost trace within the selected MSR allowance."""
    starts = [origin] if origins is None else origins
    paths = {key: (Fraction(0), [key]) for key in starts}
    frontier = []
    for key in paths:
        heappush(frontier, (Fraction(0), key))
    unresolved = set()
    while frontier:
        spent, key = heappop(frontier)
        if spent != paths[key][0]:
            continue
        if key == target:
            return {"path": paths[key][1], "cost": spent, "unresolved": []}
        if spent == limit:
            continue
        for neighbor, side in neighbors(key):
            cost, reason = step(key, neighbor, side)
            if cost is None:
                if reason:
                    unresolved.add(reason)
                continue
            next_cost = spent + cost
            if next_cost <= limit and (neighbor not in paths or next_cost < paths[neighbor][0]):
                paths[neighbor] = next_cost, paths[key][1] + [neighbor]
                heappush(frontier, (next_cost, neighbor))
    return {"path": None, "cost": None, "unresolved": sorted(unresolved)}
