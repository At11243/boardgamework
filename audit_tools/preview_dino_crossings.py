"""Rank pending transport reviews with a frozen DINO crossing experiment."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.campaign_review import pending_components
from audit_tools.crossing_backbone_experiment import checksum, encode_views
from audit_tools.map_vision_pilot import edge_sample
from audit_tools.review_training import edge_id
from maps.campaign_grid_definitions import barbarossa_grids
from rapid_map_reviewer import canonical_hex_key


TERRAIN = Path("map_terrain.json")
TRANSPORT = Path("map_transport.json")
BOARD_ART = Path("assets/maps")
GROUP_ORDER = ("transport", "details, transport", "terrain, details, transport")


def pending_keys(queue, terrain_raw, board, limit, offset=0):
    if queue.get("terrain_sha256") != sha256(terrain_raw).hexdigest():
        raise ValueError("Review queue does not match the saved terrain. Use the refreshed campaign queue.")
    if queue.get("coordinate_order") != ["column", "row"]:
        raise ValueError("Expected the saved campaign component queue.")
    records = {canonical_hex_key(tuple(row["key"])): row["properties"]
               for row in json.loads(terrain_raw.decode("utf-8-sig"))["hexes"]}
    keys = []
    seen = set()
    for group in GROUP_ORDER:
        for area, coordinates in queue["groups"].get(group, {}).items():
            board_id, region = area.split(" / ", maxsplit=1)
            if board is not None and board_id != board:
                continue
            for col, row in coordinates:
                key = canonical_hex_key((board_id, region, col, row))
                if key in seen or not pending_components(records.get(key, {}))["transport"]:
                    continue
                keys.append(key)
                seen.add(key)
                if len(keys) == offset + limit:
                    return keys[offset:]
    return keys[offset:]


def review_rows(keys, edge_scores, cutoff, focus):
    rows = []
    for key in keys:
        scores = [edge_scores.get(edge_id(key, side)) for side in range(6)]
        readable = [score for score in scores if score is not None]
        max_score = max(readable, default=None)
        quiet = len(readable) == 6 and cutoff is not None and max_score <= -cutoff
        edges = []
        for side, score in enumerate(scores):
            if score is None:
                hint = "DINO: native crossing crop unavailable"
            elif score >= 0:
                hint = "DINO: inspect for a possible crossing"
            else:
                hint = "DINO: no strong crossing signal; inspect the native edge"
            edges.append({"side": side, "model_score": score, "suggestion": "Deferred", "review_reason": hint})
        rows.append({"key": key, "edges": edges, "readable_sides": len(readable),
                     "model_quiet_candidate": quiet, "max_crossing_score": max_score})

    if focus == "quiet":
        rows.sort(key=lambda row: (not row["model_quiet_candidate"], row["readable_sides"] != 6,
                                   row["max_crossing_score"] if row["max_crossing_score"] is not None else float("inf")))
    else:
        rows.sort(key=lambda row: -(row["max_crossing_score"] if row["max_crossing_score"] is not None else -float("inf")))
    for rank, row in enumerate(rows):
        row["review_priority"] = len(rows) - rank
    return rows


def sample_edges(keys, source_hashes, view):
    by_board = defaultdict(list)
    for key in keys:
        by_board[key[0]].append(key)
    strips = {}
    QImageReader.setAllocationLimit(2048)
    for board, board_keys in by_board.items():
        filename = BOARD_ART / barbarossa_grids[board]["filename"]
        if checksum(filename) != source_hashes[filename.as_posix()]:
            raise ValueError(f"Source artwork differs from the trained experiment: {filename}")
        image = QImage(str(filename))
        if image.isNull():
            raise ValueError(f"Cannot read source artwork: {filename}")
        for key in board_keys:
            for side in range(6):
                identity = edge_id(key, side)
                if identity in strips:
                    continue
                strip = (edge_sample(image, key, side, depth=36, endpoint_margin=-8)
                         if view == "context" else edge_sample(image, key, side))
                if strip is not None:
                    strips[identity] = {view: strip}
    return strips


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", type=Path, default=Path("AI/verification-queue.json"))
    parser.add_argument("--experiment", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--board", choices=sorted(barbarossa_grids))
    parser.add_argument("--focus", choices=("crossings", "quiet"), default="crossings")
    parser.add_argument("--limit", type=int, default=48)
    parser.add_argument("--offset", type=int, default=0, help="Skip this many eligible hexes in the saved queue")
    parser.add_argument("--batch-size", type=int, default=12)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cuda")
    args = parser.parse_args()
    if args.limit < 1 or args.batch_size < 1 or args.offset < 0:
        parser.error("Limit and batch size must be positive, and offset must be nonnegative.")
    if args.output.exists():
        parser.error("Choose a fresh output path.")
    report = json.loads((args.experiment / "report.json").read_bytes())
    dataset = json.loads((args.experiment / "dataset.json").read_bytes())
    probe = args.experiment / "probe.npz"
    provenance = report["provenance"]
    view = report["encoder_view"]
    if report["diagnostic_smoke_only"] or view not in {"narrow", "context"}:
        raise ValueError("Use a full fitted crossing experiment, rather than a smoke-test report.")
    model_hashes = {path.name: checksum(path) for path in args.model_dir.iterdir()
                    if path.is_file() and path.suffix in {".json", ".safetensors"}}
    if model_hashes != provenance["vision_snapshot_sha256"] or checksum(probe) != provenance["probe_sha256"]:
        raise ValueError("Model snapshot or fitted probe differs from the evaluated experiment.")

    terrain_raw = TERRAIN.read_bytes()
    terrain_hash = sha256(terrain_raw).hexdigest()
    transport_hash = checksum(TRANSPORT)
    keys = pending_keys(json.loads(args.queue.read_bytes()), terrain_raw, args.board, args.limit, args.offset)
    if not keys:
        raise ValueError("No pending transport reviews match this selection.")
    strips = sample_edges(keys, dataset["source_artwork_sha256"], view)
    edge_scores = {}
    if strips:
        features = encode_views(list(strips.values()), args.model_dir, args.device, args.batch_size, view)
        with np.load(probe, allow_pickle=False) as weights:
            design = np.column_stack((np.ones(len(features)), (features - weights["mean"]) / weights["scale"]))
            predictions = design @ weights["coefficient"]
        if not np.isfinite(predictions).all():
            raise ValueError("The crossing model returned nonfinite scores.")
        edge_scores = dict(zip(strips, map(float, predictions)))
    rows = review_rows(keys, edge_scores, report["models"]["dino"]["cutoff"], args.focus)
    if checksum(TERRAIN) != terrain_hash or checksum(TRANSPORT) != transport_hash:
        raise ValueError("Saved mapping changed during scoring. Run again with the refreshed queue.")
    with args.output.open("x", encoding="utf-8") as output:
        json.dump({"status": "review_required", "campaign_review": 1, "dino_crossing_review": 1,
                   "terrain_sha256": terrain_hash, "transport_sha256": transport_hash,
                   "probe_sha256": provenance["probe_sha256"], "focus": args.focus, "hexes": rows}, output, indent=2)
    print(f"Ranked {len(rows)} pending hexes with {len(edge_scores)} readable physical edges. "
          f"{sum(row['model_quiet_candidate'] for row in rows)} quiet candidates need native review.")


if __name__ == "__main__":
    main()
