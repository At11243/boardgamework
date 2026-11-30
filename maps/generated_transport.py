"""Convert dated route geometry into reviewable generated-hex connections."""
from collections import defaultdict
import argparse
import json
from math import hypot
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile

from maps.map_layers import TRANSPORT_STYLES

TRANSPORT_FAMILIES = {
    "rail": frozenset(kind for kind in TRANSPORT_STYLES if "Railway" in kind or kind.endswith("RR")),
    "ferry": frozenset(("Ferry", "High Capacity Ferry")),
    "road": frozenset(("Tarmac Road", "Metalled Road", "Gravel Road", "Track")),
}


def edge_contacts(start, end, route):
    """Collect edge contacts, withholding vertex touches and along-edge routes."""
    ax, ay = start
    dx, dy = end[0] - ax, end[1] - ay
    length = hypot(dx, dy)
    for first, last in zip(route, route[1:]):
        sx, sy = last[0] - first[0], last[1] - first[1]
        if not hypot(sx, sy):
            continue
        fx, fy = first[0] - ax, first[1] - ay
        denominator = dx * sy - dy * sx
        if abs(denominator) < .001:
            if abs(fx * dy - fy * dx) > .01 * length:
                continue
            offsets = sorted(((x - ax) * dx + (y - ay) * dy for x, y in (first, last)))
            if offsets[0] <= length**2 and offsets[1] >= 0:
                yield None, "Route follows or touches a hex edge"
            continue
        side_t = (fx * sy - fy * sx) / denominator
        route_t = (fx * dy - fy * dx) / denominator
        if not (-1e-9 <= side_t <= 1 + 1e-9 and -1e-9 <= route_t <= 1 + 1e-9):
            continue
        hit = [round(ax + side_t * dx, 3), round(ay + side_t * dy, 3)]
        if min(side_t, 1 - side_t) < .015:
            yield hit, "Source trace passes near a hex vertex"
        elif min(route_t, 1 - route_t) < 1e-9:
            yield hit, "Source trace has a plotted point on a hex edge"
        else:
            yield hit, None


def transport_plan(cells, features, project):
    """Return candidate and deferred edges in the generated grid's own IDs."""
    edges = defaultdict(list)
    surfaces = {}
    for cell_id, ring, surface in cells:
        surfaces[cell_id] = surface
        for side, (a, b) in enumerate(zip(ring, ring[1:] + ring[:1])):
            edge = tuple(sorted((tuple(round(v, 4) for v in p) for p in (a, b))))
            edges[edge].append((cell_id, side))
    rows, drawn = [], []
    seen = set()
    for feature in features:
        route_id, props, geometry = feature["id"], feature["properties"], feature["geometry"]
        family = props["family"]
        if (route_id in seen or family not in TRANSPORT_FAMILIES or not props.get("source")
                or not props.get("source_date")):
            raise ValueError(f"Invalid route identity, type or provenance: {route_id}")
        seen.add(route_id)
        if geometry["type"] == "LineString":
            paths = [geometry["coordinates"]]
        elif geometry["type"] == "MultiLineString":
            paths = geometry["coordinates"]
        else:
            raise ValueError(f"Route {route_id} needs a LineString or MultiLineString.")
        paths = [[project(point) for point in line] for line in paths]
        if not paths or any(len(line) < 2 for line in paths):
            raise ValueError(f"Route {route_id} needs at least two points per line.")
        drawn.extend((family, line) for line in paths)
        for (start, end), endpoints in edges.items():
            hits = [(point, issue) for line in paths for point, issue in edge_contacts(start, end, line)]
            if not hits:
                continue
            reasons = {issue for _, issue in hits if issue}
            if len(endpoints) != 2:
                reasons.add("Route reaches the selected grid boundary")
            elif family != "ferry" and any(surfaces[cell] == "Water" for cell, _ in endpoints):
                reasons.add("Land route meets a water hex")
            cells_id = sorted(endpoints)
            rows.append({"id": "|".join((route_id, *(f"{cell}/{side}" for cell, side in cells_id))),
                         "route_id": route_id, "family": family, "source": props["source"],
                         "source_date": props["source_date"], "endpoints": cells_id,
                         "crossings_projected_m": [point for point, _ in hits if point is not None],
                         "status": "deferred" if reasons else "candidate", "reasons": sorted(reasons)})
    return {"format": "tsww-generated-transport-review", "version": 1, "edges": rows}, drawn


def stage_connections(plan, approvals, key_map, existing):
    """Merge explicitly typed approvals into a separate, loader-shaped document."""
    if (existing.get("format"), existing.get("version")) != ("tsww-barbarossa-transport", 1):
        raise ValueError("Invalid destination transport document.")
    if (plan.get("format"), plan.get("version")) != ("tsww-generated-transport-review", 1):
        raise ValueError("Invalid generated transport review.")
    rows = {row["id"]: row for row in plan["edges"]}
    if len(rows) != len(plan["edges"]):
        raise ValueError("Duplicate generated transport candidates.")
    records = list(existing["connections"])
    occupied = set()
    for record in records:
        pair = tuple(sorted((tuple(record["source_key"]), tuple(record["target_key"]))))
        occupied.add((record["type"], pair))
    for candidate_id, transport_type in approvals.items():
        row = rows.get(candidate_id)
        if (not row or row["status"] != "candidate" or len(row["endpoints"]) != 2
                or transport_type not in TRANSPORT_FAMILIES[row["family"]]):
            raise ValueError(f"Invalid approval or transport subtype: {candidate_id}")
        (first, source_side), (second, target_side) = row["endpoints"]
        keys = [key_map.get(first), key_map.get(second)]
        if any(not isinstance(key, list) or len(key) != 4 or not all(isinstance(v, str) and v for v in key[:2])
               or any(type(v) is not int for v in key[2:]) for key in keys) or keys[0] == keys[1]:
            raise ValueError(f"Missing or invalid registered destination keys: {candidate_id}")
        if not (type(source_side) is int and type(target_side) is int
                and source_side in range(6) and (source_side + 3) % 6 == target_side):
            raise ValueError(f"Expected opposite sides on a shared edge: {candidate_id}")
        identity = transport_type, tuple(sorted(map(tuple, keys)))
        if identity not in occupied:
            records.append({"source_key": keys[0], "source_side": source_side, "target_key": keys[1],
                            "target_side": target_side, "type": transport_type})
            occupied.add(identity)
    return {**existing, "connections": records}


def main():
    parser = argparse.ArgumentParser(description="Stage approved crossings as a separate transport JSON file.")
    parser.add_argument("--candidates", required=True, type=Path)
    parser.add_argument("--approvals", required=True, type=Path,
                        help="JSON object mapping candidate ID to explicitly approved TSWW subtype.")
    parser.add_argument("--key-map", required=True, type=Path,
                        help="JSON object mapping generated cell IDs to registered campaign keys.")
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.resolve() == Path(__file__).resolve().parents[1] / "map_transport.json":
        parser.error("Use a separate output for staged connections.")
    if args.output.exists():
        parser.error("Choose a new path for the staged output.")
    payloads = [json.loads(path.read_bytes()) for path in
                (args.candidates, args.approvals, args.key_map, args.base)]
    staged = stage_connections(*payloads)
    from audit_tools.campaign_review import campaign_cells
    registered = set(campaign_cells(Path(__file__).resolve().parents[1] / "assets/maps"))
    for connection in staged["connections"][len(payloads[-1]["connections"]):]:
        if any(tuple(connection[field]) not in registered for field in ("source_key", "target_key")):
            parser.error("New connections require registered canonical campaign keys.")
    data = (json.dumps(staged, indent=2) + "\n").encode("utf-8")
    output = QSaveFile(str(args.output))
    if not output.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(output.errorString())
    if output.write(data) != len(data):
        output.cancelWriting()
        raise OSError(output.errorString())
    if not output.commit():
        raise OSError(output.errorString())


if __name__ == "__main__":
    main()
