"""Recount both live map files by replaying the second pass from exact backups."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile


ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent / "blind-15197-review"))
from apply_sample_transport import atomic, editor_neighbor, encoded
import check_saved_review as checks
from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.complete_hex_pass import counts
from audit_tools.review_training import edge_id
from rapid_map_reviewer import canonical_hex_key


def digest(blob):
    return sha256(blob).hexdigest()


def content_id(terrain, transport):
    return tuple(digest(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode())
                 for doc in (terrain, transport))


def main():
    maps = Path("map_terrain.json"), Path("map_transport.json")
    live_raw = tuple(path.read_bytes() for path in maps)
    live_terrain, live_transport = map(json.loads, live_raw)
    baseline = json.loads((ROOT / "second-pass-baseline.json").read_bytes())
    packet = (ROOT / "frozen-observations.json").read_bytes()
    assert digest(packet) == baseline["packet_sha256"]
    assert digest(packet) == (ROOT / "frozen-observations.sha256").read_text().split()[0]
    checked_artwork = {}
    checks.ROOT = ROOT
    frozen_packet = json.loads(packet)
    frozen_sample_path = ROOT.parent / "blind-15197-review" / "frozen-observations.json"
    sample_bytes = frozen_sample_path.read_bytes()
    assert digest(sample_bytes) == (frozen_sample_path.parent / "frozen-observations.sha256").read_text().split()[0]
    frozen_sample = json.loads(sample_bytes)
    source_fingerprints = {
        **frozen_sample["board_artwork_sha256"],
        frozen_sample["sample"]: frozen_sample["sample_sha256"],
        frozen_packet["packet"]: frozen_packet["packet_sha256"],
        frozen_packet["artwork_pdf"]: frozen_packet["artwork_pdf_sha256"],
        frozen_packet["legend"]: frozen_packet["legend_sha256"],
        **{row["path"]: row["sha256"] for row in frozen_packet["original_artwork"].values()},
    }
    checks.verify_artwork_references({"approvals": [
        {"artwork": {"file": file, "sha256": expected}} for file, expected in source_fingerprints.items()
    ]}, checked_artwork)
    by_content = {}
    start = None
    for path in sorted(Path("map_batches").glob("campaign-review-20261128-target16197-*.json")):
        batch = json.loads(path.read_bytes())
        checks.verify_artwork_references(batch, checked_artwork)
        if batch.get("artwork_observations") and batch.get("signoffs"):
            decisions = json.loads(Path(batch["signoffs"]).read_bytes())
            manifest = json.loads((ROOT / decisions["manifest"]).read_bytes())
            references = []
            for row in batch["artwork_observations"]:
                artwork = manifest["source_artwork"][row["key"][0]]
                assert row["artwork"] == artwork["file"], path
                references.append(dict(artwork=artwork, sheet=row["sheet"],
                                       sheet_sha256=row["sheet_sha256"]))
            checks.verify_artwork_references({"approvals": references}, checked_artwork)
        with ZipFile(batch["backup"]) as archive:
            assert archive.testzip() is None
            before = tuple(archive.read(p.name) for p in maps)
        for field, blob in zip(("terrain_sha256", "transport_sha256"), before):
            assert digest(blob) == batch[field], path
        terrain, transport = map(json.loads, before)
        identity = content_id(terrain, transport)
        assert identity not in by_content, path
        by_content[identity] = path, batch
        if digest(before[0]) == baseline["terrain_sha256"] and digest(before[1]) == baseline["transport_sha256"]:
            assert start is None
            start = terrain, transport

    cells = set(campaign_cells(Path("assets/maps")))
    assert start is not None
    terrain, transport = start
    assert counts(terrain, cells) == baseline["baseline"]
    outside = {tuple(row["key"]): row["properties"] for row in terrain["hexes"]
               if tuple(row["key"]) not in cells}
    start_connections = len(transport["connections"])
    chain = []
    while by_content:
        path, batch = by_content.pop(content_id(terrain, transport))
        assert counts(terrain, cells) == batch["before"]
        link_count = len(transport["connections"])
        occupied = {(canonical_hex_key(link[f"{end}_key"]), link[f"{end}_side"])
                    for link in transport["connections"] for end in ("source", "target")}
        terrain, transport = checks.replay(terrain, transport, batch)
        assert counts(terrain, cells) == batch["after"]
        for link in transport["connections"][link_count:]:
            key_a, key_b = (tuple(link[f"{end}_key"]) for end in ("source", "target"))
            side_a, side_b = (link[f"{end}_side"] for end in ("source", "target"))
            assert key_a != key_b and key_a in cells and key_b in cells
            assert (edge_id(key_a, side_a) == edge_id(key_b, side_b)
                    or editor_neighbor(key_a, side_a) == (key_b, side_b)), link
            assert (key_a, side_a) not in occupied and (key_b, side_b) not in occupied, link
            occupied.update(((key_a, side_a), (key_b, side_b)))
        chain.append(dict(evidence=str(path), backup=batch["backup"], before=batch["before"],
                          after=batch["after"], edited_records=len(batch["edits"]),
                          new_links=len(transport["connections"]) - link_count,
                          deferred=batch.get("deferred", [])))

    assert terrain == live_terrain and transport == live_transport
    assert tuple(path.read_bytes() for path in maps) == live_raw
    records = {canonical_hex_key(r["key"]): r["properties"] for r in terrain["hexes"]}
    assert len(records) == len(terrain["hexes"])
    assert outside == {key: props for key, props in records.items() if key not in cells}
    queue, groups = Counter(), defaultdict(lambda: defaultdict(list))
    for key in sorted(cells):
        pending = ", ".join(name for name, value in pending_components(records.get(key, {})).items() if value)
        queue[pending or "complete"] += 1
        if pending:
            groups[pending][f"{key[0]} / {key[1]}"].append(key[2:])
    current = counts(terrain, cells)
    assert current["fully_verified"] == queue["complete"]
    assert sum(queue.values()) == current["total"]
    pending_deferrals = defaultdict(list)
    for step in chain:
        for row in step["deferred"]:
            if isinstance(row, dict) and "key" in row:
                key = tuple(row["key"])
                if any(pending_components(records.get(key, {})).values()):
                    pending_deferrals[key].append({"batch": step["evidence"], "reasons": row["reasons"]})
    closing_preview = ROOT / "river_crossing_details_ak-preview.json"
    if closing_preview.exists():
        for row in json.loads(closing_preview.read_bytes())["deferred"]:
            key = tuple(row["key"])
            if any(pending_components(records.get(key, {})).values()):
                pending_deferrals[key].append({"batch": str(closing_preview), "reasons": row["reasons"]})
    atomic(ROOT / "second-pass-deferrals.json", encoded([
        dict(key=key, pending=pending_components(records.get(key, {})), reviews=items)
        for key, items in sorted(pending_deferrals.items())
    ]))
    atomic(Path("AI/verification-queue.json"), encoded(dict(terrain_sha256=digest(live_raw[0]), totals=queue,
                                                          coordinate_order=["column", "row"], groups=groups)))
    report = dict(start=baseline["baseline"], final=current, target=baseline["target"],
                  gain=current["fully_verified"] - baseline["baseline"]["fully_verified"],
                  gap=max(0, baseline["target"] - current["fully_verified"]),
                  queue=queue, records_outside_playable=len(set(records) - cells),
                  terrain_sha256=digest(live_raw[0]), transport_sha256=digest(live_raw[1]),
                  frozen_packet_sha256=digest(packet), initial_connections=start_connections,
                  final_connections=len(transport["connections"]), batches=len(chain),
                  remaining_deferrals=len(pending_deferrals), source_references=len(checked_artwork))
    atomic(ROOT / "second-pass-integrity.json", encoded({**report, "chain": chain}))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
