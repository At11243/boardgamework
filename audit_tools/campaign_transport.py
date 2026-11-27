"""Run the transport models for all unfinished campaign hexes, one sheet at a time."""

import argparse
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
from shutil import copyfile

from audit_tools.campaign_review import campaign_cells
from audit_tools.map_vision_pilot import propose
from rapid_map_reviewer import canonical_hex_key


def run_fingerprints(terrain, transport, bundle, rail_detail=None):
    candidates = [bundle / "models.json", bundle / "transport.npz", *(rail_detail or ())]
    return {"terrain_sha256": sha256(terrain).hexdigest(), "transport_sha256": sha256(transport).hexdigest(),
            "models_sha256": [sha256(path.read_bytes()).hexdigest() for path in candidates]}


def completed_sheet(path, keys, model_hashes):
    try:
        report = json.loads(path.read_bytes())
        proposed = [tuple(row["key"]) for row in report["hexes"]]
        checkpoint_hashes = [sha256(path.with_name("models.json").read_bytes()).hexdigest(),
                             report["crossing_cnn_sha256"],
                             *(source["sha256"] for source in report.get("rail_detail", []))]
    except (OSError, TypeError, KeyError, ValueError):
        return None
    if (report.get("status") != "review_required" or checkpoint_hashes != model_hashes
            or len(proposed) != len(keys) or set(proposed) != set(keys)):
        return None
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True, help="Directory with models.json and transport.npz.")
    parser.add_argument("--rail-detail", type=Path, nargs=2, metavar=("ROAD_RAIL_CNN", "CAPACITY_CNN"))
    parser.add_argument("--resume", action="store_true", help="Reuse completed sheets from the same map and models.")
    args = parser.parse_args()
    terrain, transport = Path("map_terrain.json"), Path("map_transport.json")
    raw, links = terrain.read_bytes(), transport.read_bytes()
    done = {canonical_hex_key(tuple(row["key"])) for row in json.loads(raw.decode("utf-8-sig"))["hexes"]
            if row["properties"].get("transport_review_status") == "Verified"}
    all_keys = [key for key in campaign_cells(Path("assets/maps")) if key not in done]
    identity = run_fingerprints(raw, links, args.bundle, args.rail_detail)
    manifest = args.output / "run.json"
    if args.resume:
        if not manifest.is_file() or json.loads(manifest.read_bytes()) != identity:
            raise ValueError("The map or models changed since this transport run began.")
        if (args.output / "proposals.json").exists():
            raise FileExistsError("The combined transport proposal file already exists.")
    else:
        args.output.mkdir(parents=True, exist_ok=False)
        with manifest.open("x", encoding="utf-8") as file:
            json.dump(identity, file)
    result = {"status": "review_required", "campaign_transport": 1, **identity, "hexes": []}
    for board, keys in groupby(all_keys, key=lambda key: key[0]):
        board_path = args.output / board.replace(" ", "-").lower()
        keys = list(keys)
        proposal_path = board_path / "proposals.json"
        if args.resume and (saved := completed_sheet(proposal_path, keys, identity["models_sha256"])):
            result["hexes"].extend(saved["hexes"])
            print(f"{board}: reused {len(keys):,} scanned hexes.", flush=True)
            continue
        # Preserve an interrupted sheet for diagnosis without treating a
        # partial write as a completed scan.
        if board_path.exists():
            attempt = 1
            while (archive := board_path.with_name(f"{board_path.name}-interrupted-{attempt}")).exists():
                attempt += 1
            board_path.rename(archive)
        board_path.mkdir()
        targets = board_path / "targets.json"
        targets.write_text(json.dumps(keys), encoding="utf-8")
        copyfile(args.bundle / "models.json", board_path / "models.json")
        print(f"{board}: {len(keys):,} hexes to scan.", flush=True)
        propose(board_path, targets, crossing_cnn=args.bundle / "transport.npz",
                vertex_review=True, coastal_review=True, ferry_review=True, stroke_review=True,
                rail_detail=args.rail_detail, rail_tie_review=bool(args.rail_detail))
        report = completed_sheet(proposal_path, keys, identity["models_sha256"])
        if report is None:
            raise ValueError(f"{board} output did not cover the expected keys.")
        result["hexes"].extend(report["hexes"])
    if run_fingerprints(terrain.read_bytes(), transport.read_bytes(), args.bundle, args.rail_detail) != identity:
        raise ValueError("The map or models changed during scanning. Generate the suggestions again.")
    with (args.output / "proposals.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, separators=(",", ":"))
    print(f"Wrote transport model results for {len(result['hexes']):,} hexes.", flush=True)


if __name__ == "__main__":
    main()
