"""Prepare a campaign-wide review queue from the original map sheets."""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path

from PySide6.QtGui import QImage, QImageReader

from audit_tools.terrain import region_for
from maps.campaign_grid_definitions import barbarossa_grids
from maps.mapping_fields import terrain_component_verified
from rapid_map_reviewer import analyze_hex_complete, board_cells, canonical_hex_key


def pending_components(properties):
    return {
        "terrain": not terrain_component_verified(properties),
        "details": properties.get("review_status") != "Verified",
        "transport": properties.get("transport_review_status") != "Verified",
    }


def campaign_cells(artwork):
    cells = set()
    for board, definition in barbarossa_grids.items():
        size = QImageReader(str(artwork / definition["filename"])).size()
        if not size.isValid():
            raise ValueError(f"Cannot read {board} artwork.")
        cells.update(key for key, _, _, _, _ in board_cells(board, size.width(), size.height()))
    return sorted(cells)


def make_review_row(key, pending, prediction):
    row = {"key": key, "pending": pending, "edges": []}
    if prediction is None:
        row.update(artwork_unavailable=True, review_priority=3)
        return row
    if pending["terrain"]:
        row["terrain_suggestion"] = {"surface": prediction["surface"], "terrain": prediction["terrain"]}
    if pending["details"]:
        row["detail_suggestions"] = {
            "settlement": prediction.get("settlement_candidate"),
            "port": prediction.get("port_candidate"),
            "settlement_ink": prediction.get("has_settlement", False),
            "river_sides": list(prediction.get("river_candidates", {})),
            "escarpment_sides": prediction.get("escarpment_sides", []),
        }
    if pending["transport"]:
        row["edges"] = [{"side": int(side), "suggestion": "Deferred", "review_reason": "Possible transport ink"}
                        for side in prediction.get("transport_sides", {})]
    row["review_priority"] = int(bool(
        row["edges"] or any(row.get("detail_suggestions", {}).values())
        or (pending["terrain"] and not prediction["terrain"])))
    return row


def join_transport_hints(rows, model):
    proposals = {tuple(row["key"]): row for row in model["hexes"]}
    for row in rows:
        proposal = proposals.get(tuple(row["key"]))
        if not proposal:
            continue
        if row["pending"]["terrain"] and proposal.get("lake_symbol"):
            row["lake_symbol"] = proposal["lake_symbol"]
        if not row["pending"]["transport"]:
            continue
        native = {edge["side"]: edge for edge in row["edges"]}
        for edge in proposal["edges"]:
            side = edge["side"]
            if edge["suggestion"] != "No crossing":
                native[side] = edge
            elif side in native:
                native[side] = {"side": side, "suggestion": "Deferred",
                                "review_reason": "Native scan and transport model disagree"}
        read_sides = {edge["side"] for edge in proposal["edges"]}
        for side in set(range(6)) - read_sides:
            native.setdefault(side, {"side": side, "suggestion": "Deferred",
                                     "review_reason": "Edge artwork unavailable to the model"})
        row["edges"] = [native[s] for s in sorted(native)]
        row["transport_model_sides"] = sorted(read_sides)
        if row["edges"]:
            row["review_priority"] = max(row["review_priority"], 2)


def build_queue(terrain_raw, transport_raw, artwork, on_board=None):
    records = {}
    for entry in json.loads(terrain_raw.decode("utf-8-sig"))["hexes"]:
        key = tuple(entry["key"])
        # Save files use canonical keys. Refuse conflicting aliases so an
        # existing verification can never disappear from the review counts.
        canonical = canonical_hex_key(key)
        if canonical in records and records[canonical] != entry["properties"]:
            raise ValueError(f"Conflicting terrain records for {canonical}.")
        records[canonical] = entry["properties"]
    QImageReader.setAllocationLimit(2048)
    output = {"status": "review_required", "campaign_review": 1, "boards": {},
              "terrain_sha256": sha256(terrain_raw).hexdigest(),
              "transport_sha256": sha256(transport_raw).hexdigest(), "hexes": []}
    for board, keys in groupby(campaign_cells(artwork), key=lambda key: key[0]):
        image = QImage(str(artwork / barbarossa_grids[board]["filename"]))
        if image.isNull():
            raise ValueError(f"Cannot read {board} artwork.")
        counts = Counter()
        for key in keys:
            counts["total"] += 1
            pending = pending_components(records.get(key, {}))
            if not any(pending.values()):
                counts["fully_reviewed"] += 1
                continue
            prediction = analyze_hex_complete(image, region_for(key)["grid"], *key[2:])
            output["hexes"].append(make_review_row(key, pending, prediction))
            counts.update({**pending, "unavailable": prediction is None})
            counts["pending"] += 1
        output["boards"][board] = dict(counts)
        if on_board:
            on_board(board, dict(counts))
        del image
    return output


def record_verified_transport(queue, keys):
    reviewed = []
    for row in queue["hexes"]:
        key = tuple(row["key"])
        if key in keys:
            if not row["pending"]["transport"]:
                raise ValueError(f"Transport was already reviewed for {key}.")
            row["pending"]["transport"] = False
            row["edges"] = []
            counts = queue["boards"][key[0]]
            counts["transport"] -= 1
            if not any(row["pending"].values()):
                counts["fully_reviewed"] += 1
                counts["pending"] -= 1
                continue
            if row["review_priority"] == 2:
                row["review_priority"] = int(any(row.get("detail_suggestions", {}).values()))
        reviewed.append(row)
    queue["hexes"] = reviewed


def record_verified_terrain_component(queue, keys):
    indexed = {tuple(row["key"]): row for row in queue["hexes"] if row["pending"]["terrain"]}
    if not keys <= indexed.keys() or any(not indexed[key]["pending"]["details"] for key in keys):
        raise ValueError("The terrain plan includes a hex outside the unfinished terrain queue.")
    for key in keys:
        row = indexed[key]
        row["pending"]["terrain"] = False
        row.pop("terrain_suggestion", None)
        row.pop("lake_symbol", None)
        queue["boards"][key[0]]["terrain"] -= 1
        if row["review_priority"] == 1:
            row["review_priority"] = int(any(row.get("detail_suggestions", {}).values()) or bool(row["edges"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", type=Path, help="Optional map-vision proposals to combine with the native scan.")
    parser.add_argument("--native", type=Path, help="Reuse a native campaign scan made from the same saved map.")
    parser.add_argument("--apply-land-transport", type=Path,
                        help="Apply an inspected uniform-land transport plan and update the output queue.")
    parser.add_argument("--apply-water-terrain", type=Path,
                        help="Apply an inspected open-water terrain plan and update the output queue.")
    parser.add_argument("--apply-open-water-transport", type=Path,
                        help="Apply an inspected empty-transport plan for verified water hexes.")
    parser.add_argument("--apply-native-land", type=Path,
                        help="Apply an inspected native land terrain plan and update the output queue.")
    parser.add_argument("--backup", type=Path, help="Required backup destination when applying a plan.")
    args = parser.parse_args()
    plans = [args.apply_land_transport, args.apply_water_terrain, args.apply_open_water_transport, args.apply_native_land]
    if sum(plan is not None for plan in plans) > 1:
        parser.error("Apply one plan at a time since each plan is pinned to its input map.")
    if any(plans) and args.backup is None:
        parser.error("Applying a plan requires --backup")
    if (args.apply_open_water_transport or args.apply_native_land) and not args.native:
        parser.error("The selected verification plan requires the current campaign queue via --native")
    terrain = Path("map_terrain.json")
    transport = Path("map_transport.json")
    raw, links = terrain.read_bytes(), transport.read_bytes()
    fingerprints = {"terrain_sha256": sha256(raw).hexdigest(), "transport_sha256": sha256(links).hexdigest()}
    if args.native:
        queue = json.loads(args.native.read_bytes())
        if (queue.get("campaign_review") != 1
                or any(queue.get(field) != value for field, value in fingerprints.items())):
            raise ValueError("The native campaign queue does not match the current map.")
    else:
        queue = build_queue(raw, links, Path("assets/maps"), lambda board, counts: print(board, counts, flush=True))
    if args.model:
        model = json.loads(args.model.read_bytes())
        expected = {tuple(row["key"]) for row in queue["hexes"] if row["pending"]["transport"]}
        actual = [tuple(row["key"]) for row in model["hexes"]]
        if (model.get("campaign_transport") != 1
                or any(model.get(field) != value for field, value in fingerprints.items())
                or len(actual) != len(expected) or set(actual) != expected):
            raise ValueError("The transport proposals are incomplete or do not match the current map.")
        join_transport_hints(queue["hexes"], model)
    if terrain.read_bytes() != raw or transport.read_bytes() != links:
        raise ValueError("The map changed during the scan. Generate the queue again.")
    if args.output.exists():
        raise FileExistsError(args.output)
    if args.apply_land_transport:
        from audit_tools.verify_plain_land_transport import apply_plan

        plan = json.loads(args.apply_land_transport.read_bytes())
        selected = {tuple(key) for key in plan["accepted"]}
        pending_keys = {tuple(row["key"]) for row in queue["hexes"] if row["pending"]["transport"]}
        if not selected <= pending_keys:
            raise ValueError("The transport verification plan includes a hex outside the pending queue.")
        record_verified_transport(queue, selected)
        queue["verified_transport_by_run"] = apply_plan(plan, terrain, transport, args.backup)
        queue["terrain_sha256"] = sha256(terrain.read_bytes()).hexdigest()
    if args.apply_water_terrain:
        from audit_tools.verify_open_water_terrain import apply_plan

        plan = json.loads(args.apply_water_terrain.read_bytes())
        record_verified_terrain_component(queue, {tuple(key) for key in plan["accepted"]})
        queue["verified_water_terrain_by_run"] = apply_plan(plan, terrain, transport, args.backup)
        queue["terrain_sha256"] = sha256(terrain.read_bytes()).hexdigest()
    if args.apply_open_water_transport:
        from audit_tools.verify_open_water_transport import apply_plan

        plan = json.loads(args.apply_open_water_transport.read_bytes())
        queue["verified_water_transport_by_run"] = apply_plan(plan, queue, terrain, transport, args.backup)
        record_verified_transport(queue, {tuple(key) for key in plan["accepted"]})
        queue["terrain_sha256"] = sha256(terrain.read_bytes()).hexdigest()
    if args.apply_native_land:
        from audit_tools.verify_native_land import apply_plan

        plan = json.loads(args.apply_native_land.read_bytes())
        count = apply_plan(plan, queue, terrain, transport, args.backup)
        queue[f"verified_{plan.get('terrain', 'Steppe').lower()}_terrain_by_run"] = count
        record_verified_terrain_component(queue, {tuple(key) for key in plan["accepted"]})
        queue["terrain_sha256"] = sha256(terrain.read_bytes()).hexdigest()
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(queue, stream, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {len(queue['hexes']):,} unfinished hexes to {args.output}.", flush=True)


if __name__ == "__main__":
    main()
