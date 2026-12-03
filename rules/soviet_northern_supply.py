"""R16a 17.C.10.d.v–vii. Printed p157 / PDF p159."""

from itertools import pairwise

from rules.foundations import to_fraction


ORANIENBAUM_SUPPLY = "oranienbaum_supply"
ROAD_OF_LIFE_REVIEW = "road_of_life_review"
ORANIENBAUM = ("Map 5", "FB-PG", 47, 71)  # PG:2025
KRONSHTADT = ("Map 5", "FB-PG", 47, 72)   # PG:2125
VOLKHOV = ("Map 5", "FB-PG", 47, 78)      # PG:2725
LADOGA_ENGINEER = ("Map 5", "FB-PG", 46, 77)  # PG:2626
NOVAYA_LADOGA = ("Map 5", "FB-PG", 46, 78)    # PG:2726
KOBONO = ("Map 5", "FB-PG", 46, 76)           # PG:2526
KOKKOREVO = ("Map 5", "FB-PG", 46, 75)        # PG:2426
SYASSTROY = ("Map 5", "FB-PG", 44, 79)        # PG:2828


def map5(region, coords):
    return tuple(("Map 5", region, *coord) for coord in coords)


# Scoped transport readings from Map 05.BHB.png and the UICFB Terrain Key.
# Zaborye, Velikiy Dvor, Lakhta, Nikulskoye, Shugozero, Novinka, Karpino.
_ROAD_TRUNK = map5("FB-QG", ((50, 87), (49, 86), (49, 85), (49, 84), (48, 84), (47, 83),
                           (48, 83), (48, 82), (47, 81), (46, 81)))
_ROAD_TRUNK += map5("FB-PG", ((45, 80), (45, 79)))
ROAD_OF_LIFE_PATHS = (
    _ROAD_TRUNK + (SYASSTROY,),
    _ROAD_TRUNK + (("Map 5", "FB-PG", 46, 79), VOLKHOV, NOVAYA_LADOGA, LADOGA_ENGINEER, KOBONO),
)
ROAD_OF_LIFE_SITES = tuple(dict.fromkeys(site for path in ROAD_OF_LIFE_PATHS for site in path))
ROAD_OF_LIFE_SWAMP_LINKS = {frozenset(edge) for edge in pairwise((NOVAYA_LADOGA, LADOGA_ENGINEER, KOBONO))}
ROAD_OF_LIFE_TRACKS = ({frozenset(edge) for edge in pairwise(_ROAD_TRUNK)} | ROAD_OF_LIFE_SWAMP_LINKS)

# Virma, Sumskiy Posad, the intervening crossing, Nyukcha, central gap,
# Kusha, Maloshukya, Ponga, Medvedevskaya. The QG references in order:
# 0348, 0347, 0446, 0445, 0545, 0645, 0746, 0846, 0946.
ONEGA_ROUTE = map5("FB-QG", ((24, 84), (25, 84), (26, 85), (27, 85), (27, 86),
                           (27, 87), (26, 88), (26, 89), (26, 90)))
ONEGA_RAIL = "Broad Gauge Low Cap RR"
ONEGA_CROSSINGS = {
    frozenset(edge): ("river" if index in (1, 3) else "clear")
    for index, edge in enumerate(pairwise(ONEGA_ROUTE))
}


def onega_project(turn):
    date = turn["year"], turn["month"], turn["half"]
    ready = date >= (1942, 1, "II")
    complete = date >= (1942, 1, "I")
    steps = sum(date >= (1941, month, "I") for month in (8, 10, 12))
    heads = (ONEGA_ROUTE[steps], ONEGA_ROUTE[-1 - steps]) if not complete else ()
    return {"ready": ready, "complete": complete, "railheads": heads}


def road_of_life_leg(origin, destination):
    if origin == destination:
        return ()
    for branch in ROAD_OF_LIFE_PATHS:
        if origin not in branch or destination not in branch:
            continue
        start, end = branch.index(origin), branch.index(destination)
        if start < end:
            return branch[start:end + 1]
        return tuple(reversed(branch[end:start + 1]))
    return ()


def road_of_life_track_sites(path):
    return {site for edge in pairwise(path) if frozenset(edge) in ROAD_OF_LIFE_TRACKS for site in edge}


def road_of_life_needs_engineers(path, conditions):
    need_engineers = False
    for edge in pairwise(path):
        if frozenset(edge) not in ROAD_OF_LIFE_TRACKS:
            continue
        for site in edge:
            quality, frozen = conditions[site]
            if quality not in ("G", "P", "S") or type(frozen) is not int or frozen not in (0, 1, 2):
                raise ValueError("Roll and confirm current weather along the selected track leg.")
            if quality in ("P", "S"):
                if frozenset(edge) not in ROAD_OF_LIFE_SWAMP_LINKS:
                    raise ValueError("The track outside the Novaya Ladoga–Kobono exception needs a usable road in this weather.")
                need_engineers |= frozen == 0
    return need_engineers


def validate_road_of_life_review(row, canonical_key=tuple, hexes=None):
    if not isinstance(row, dict) or row.get("side") != "allied":
        raise ValueError("The Road of Life review belongs to the Soviet side.")
    window = row.get("player_turn")
    if (not isinstance(window, list) or len(window) != 2 or type(window[0]) is not int or window[0] < 1
            or type(window[1]) is not int or window[1] not in (0, 1)
            or row.get("qm") not in ("LF1", "LF2")
            or any(not isinstance(row.get(key), str) or not row[key].strip() for key in ("unit_id", "ruling"))):
        raise ValueError("Record the Soviet turn, LF quartermaster, and reviewed route evidence.")
    path = row.get("path")
    if (not isinstance(path, list) or len(path) < 2 or any(
            not isinstance(site, (list, tuple)) or len(site) != 4
            or not all(isinstance(part, str) for part in site[:2])
            or not all(type(part) is int for part in site[2:]) for site in path)):
        raise ValueError("Select a land leg on the printed Road of Life.")
    path = tuple(canonical_key(site) for site in path)
    if path != road_of_life_leg(path[0], path[-1]) or hexes is not None and any(site not in hexes for site in path):
        raise ValueError("The QMSR must stay on one printed Road of Life branch.")
    points, sp = (to_fraction(row.get(key)) for key in ("points", "sp"))
    if not len(path) - 1 <= points <= 16 or not 0 < sp <= 20:
        raise ValueError("LF1 and LF2 each allow 16 QMSR points and 20 SP.")
    engineers, weather = row.get("engineers"), row.get("track_weather")
    if (not isinstance(engineers, list) or len(engineers) not in (0, 2)
            or any(not isinstance(uid, str) or not uid for uid in engineers) or len(set(engineers)) != len(engineers)):
        raise ValueError("Record the two distinct engineers if the weather exception is used.")
    track_sites = road_of_life_track_sites(path)
    if not isinstance(weather, list):
        raise ValueError("Record track weather on the reviewed QMSR.")
    conditions = {}
    for item in weather:
        if (not isinstance(item, list) or len(item) != 3 or not isinstance(item[0], (list, tuple))
                or len(item[0]) != 4 or any(not isinstance(part, (str, int)) for part in item[0])
                or item[1] not in ("G", "P", "S") or type(item[2]) is not int or item[2] not in (0, 1, 2)):
            raise ValueError("Record the weather and swamp freezing tier for each reviewed track hex.")
        site = tuple(item[0])
        if site not in track_sites or site in conditions:
            raise ValueError("Record each reviewed track hex once.")
        conditions[site] = item[1], item[2]
    if conditions.keys() != track_sites:
        raise ValueError("Record weather for the full track leg.")
    if road_of_life_needs_engineers(path, conditions) != bool(engineers):
        raise ValueError("The track weather determines whether the two Soviet engineers are required.")
    return {**row, "path": [list(site) for site in path], "points": str(points), "sp": str(sp)}


def northern_supply_history(entries):
    """Keep the allowances cumulative across repeated reviews and campaign reloads."""
    qm_slots, oranienbaum = set(), {}
    paid = set()
    for entry in entries:
        row = entry.get("payload", {})
        if entry["kind"] == "supply_logistics" and row.get("operation") == "gsp_general":
            if row.get("side") == "allied" and row.get("nation") == "soviet union":
                paid.add((tuple(row["player_turn"]), tuple(row["hex_key"])))
        if entry["kind"] == ROAD_OF_LIFE_REVIEW:
            slot = tuple(row["player_turn"]), row["qm"]
            if slot in qm_slots:
                raise ValueError("This LF quartermaster already has a Road of Life allocation this Player Turn.")
            qm_slots.add(slot)
        elif entry["kind"] == ORANIENBAUM_SUPPLY:
            window = tuple(row["player_turn"])
            if row["status"] == "E1" and (window, tuple(row["spent_at"])) not in paid:
                raise ValueError("Record General Supply spending in Leningrad before allocating barge E1 supply.")
            allocated = oranienbaum.setdefault(window, {})
            for uid, sp in row["points"].items():
                if uid in allocated:
                    raise ValueError("This counter has already drawn Oranienbaum barge supply this Player Turn.")
                allocated[uid] = to_fraction(sp)
            if sum(allocated.values()) > 16:
                raise ValueError("The Oranienbaum barge link can supply up to 16 SP per Soviet Initial Phase.")
