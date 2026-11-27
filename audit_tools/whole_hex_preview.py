"""Read-only campaign counts for plain-water and model-empty hexes."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
from random import Random

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.auto_verify_water import WATER, eligible, plain_water, plain_water_edges
from audit_tools.map_vision_pilot import edge_sample, line_continuity_features, possible_ferry, predict, vertex_crossing_score
from audit_tools.model_agreement import load_cnn
from audit_tools.terrain import crop_hex, region_for, rgb_array
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center, hex_vertices, is_playable_hex
from rapid_map_reviewer import canonical_hex_key


def edge_signature(vertices, side):
    return tuple(sorted(tuple(round(value, 3) for value in vertices[i]) for i in (side, (side + 1) % 6)))


def reciprocal_edges(keys):
    edges = defaultdict(list)
    for key in keys:
        grid = region_for(key)["grid"]
        vertices = hex_vertices(grid, *hex_center(grid, *key[2:]))
        for side in range(6):
            edges[edge_signature(vertices, side)].append((key, side))
    result = {}
    for ends in edges.values():
        if len(ends) == 2 and ends[0][0] != ends[1][0]:
            first, second = ends
            result[first], result[second] = second, first
    return result


def clean_water_properties(properties):
    if eligible(properties):
        return True
    return (properties.get("review_status") == "Verified"
            and properties.get("terrain") == ["Lake/Sea"] and properties.get("surface") == "Water"
            and all(properties.get(field) in (None, "", [], {}, "Unknown")
                    for field in ("settlement", "port", "hexsides")))


def grid_only_water_image(image, key):
    # The older terrain check ignores the middle of each strip, where a
    # superhex or other thicker line can sit directly on the regular grid.
    if not plain_water_edges(image, key):
        return False
    for side in range(6):
        middle = edge_sample(image, key, side)[19:30]
        ink = np.any(middle != WATER, axis=2)
        if ink.sum(axis=0).max() > 5 or middle[:, :, 0].max() > 18:
            return False
    return True


def scan(records, linked, bundle, sample_size, boards=None):
    source = json.loads((bundle / "models.json").read_bytes())
    cnn = bundle / "transport.npz"
    if sha256(cnn.read_bytes()).hexdigest() != source["crossing_cnn"]["sha256"]:
        raise ValueError("Crossing CNN does not match the bundle.")
    cutoff = source["crossing_cnn"]["cutoffs"].get("No crossing")
    classify = load_cnn(cnn, average_reflections=True, expected_classes={"Crossing", "No crossing"})
    QImageReader.setAllocationLimit(2048)
    report = {}
    for board, members in groupby(sorted(records), key=lambda key: key[0]):
        if boards and board not in boards:
            continue
        keys = list(members)
        opposite = reciprocal_edges(keys)
        image = QImage(str(Path("assets/maps") / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Cannot read {board} artwork.")
        candidates = [key for key in keys if records[key].get("transport_review_status") in (None, "Unknown")
                      and key not in linked]
        rand = Random(f"whole-hex-v1:{board}")
        sample = rand.sample(candidates, min(sample_size, len(candidates)))
        accepted, ring_count, water_cache, edge_cache = [], 0, {}, {}

        def plain_core(key):
            if key not in water_cache:
                crop, mask, _ = crop_hex(image, key)
                water_cache[key] = (crop is not None
                                    and crop.pixelColor(crop.width() // 2, crop.height() // 2).getRgb()[:3]
                                    == tuple(WATER) and plain_water(rgb_array(crop), mask))
            return water_cache[key]

        def empty_edge(edge):
            if edge not in edge_cache:
                strip = edge_sample(image, *edge)
                empty = False
                if strip is not None and cutoff is not None:
                    rgb = strip.astype(float)
                    baseline, _ = predict(source["crossing"], np.r_[np.zeros(60),
                                          line_continuity_features(rgb, rgb.mean(axis=2))])
                    if (baseline == "No crossing" and not possible_ferry(strip)
                            and vertex_crossing_score(strip) < .65):
                        label, margin = classify(strip)
                        empty = label == "No crossing" and margin >= cutoff
                edge_cache[edge] = empty
            return edge_cache[edge]

        sample_outcomes = []
        for key in candidates:
            edges = [(key, side) for side in range(6)]
            twins = [opposite.get(edge) for edge in edges]
            if (all(twins) and clean_water_properties(records[key]) and plain_core(key)
                    and grid_only_water_image(image, key)):
                accepted.append(key)
                ring_count += all(plain_core(neighbor) for neighbor, _ in twins)
        water = set(accepted)
        for key in sample:
            edges = [(key, side) for side in range(6)]
            twins = [opposite.get(edge) for edge in edges]
            empty = all(twins) and all(empty_edge(edge) for edge in [*edges, *twins])
            sample_outcomes.append({"key": key, "empty_transport": bool(empty), "plain_water": key in water,
                                    "terrain_verified": records[key].get("review_status") == "Verified"})
        report[board] = {"transport_candidates": len(candidates), "plain_water_candidates": accepted,
                         "plain_water_with_clean_neighbors": ring_count,
                         "plain_water_terrain_already_verified": sum(
                             records[key].get("review_status") == "Verified" for key in water),
                         "sample": sample_outcomes}
        print(board, len(keys), len(candidates), len(accepted), sum(r["empty_transport"] for r in sample_outcomes),
              flush=True)
        del image
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sample-per-board", type=int, default=20)
    parser.add_argument("--board", action="append", choices=barbarossa_grids)
    args = parser.parse_args()
    if args.sample_per_board < 0:
        parser.error("--sample-per-board must be nonnegative")
    raw = Path("map_terrain.json").read_bytes()
    links = Path("map_transport.json").read_bytes()
    records = {tuple(row["key"]): row["properties"] for row in json.loads(raw)["hexes"]
               if is_playable_hex(*row["key"]) and canonical_hex_key(row["key"]) == tuple(row["key"])}
    linked = {canonical_hex_key(link[f"{end}_key"]) for link in json.loads(links)["connections"]
              for end in ("source", "target")}
    result = scan(records, linked, args.bundle, args.sample_per_board, args.board)
    summary = Counter()
    for board in result.values():
        summary["plain_water"] += len(board["plain_water_candidates"])
        summary["sample"] += len(board["sample"])
        summary["sample_empty_transport"] += sum(row["empty_transport"] for row in board["sample"])
        summary["sample_empty_terrain_verified"] += sum(row["empty_transport"] and row["terrain_verified"]
                                                       for row in board["sample"])
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump({"mode": "preview_only", "terrain_sha256": sha256(raw).hexdigest(),
                   "transport_sha256": sha256(links).hexdigest(), "summary": summary, "boards": result},
                  stream, indent=2)
    print(dict(summary))


if __name__ == "__main__":
    main()
