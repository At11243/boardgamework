"""Replay each recovery archive and recalculate canonical campaign totals."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from apply_sample_transport import ROOT, atomic, editor_neighbor, encoded
from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.complete_hex_pass import counts
from audit_tools.review_training import edge_id
from rapid_map_reviewer import canonical_hex_key


def verify_artwork_references(batch, hashes):
    def checked(path, expected):
        path = Path(path)
        if path not in hashes:
            hashes[path] = sha256(path.read_bytes()).hexdigest()
        assert hashes[path] == expected, path

    for row in [*batch.get("edits", []), *batch.get("approvals", []), *batch.get("deferred", [])]:
        if not isinstance(row, dict):
            continue
        artwork = row.get("artwork")
        if isinstance(artwork, dict) and "file" in artwork and "sha256" in artwork:
            checked(artwork["file"], artwork["sha256"])
        if row.get("sheet") and row.get("sheet_sha256"):
            checked(ROOT / row["sheet"], row["sheet_sha256"])
    for row in batch.get("reviews", []):
        if row.get("sheet") and row.get("image_sha256"):
            checked(ROOT / row["sheet"], row["image_sha256"])


def replay(terrain, network, batch):
    index = {tuple(r["key"]): r for r in terrain["hexes"]}
    for change in batch["edits"]:
        key = tuple(change["key"])
        prior = index.get(key, {}).get("properties", {})
        assert prior == change["before"], key
        patch = change.get("patch")
        if change.get("new_record"):
            assert key not in index
            index[key] = {"key": list(key), "properties": {}}
            terrain["hexes"].append(index[key])
        if patch is not None:
            index[key]["properties"].update(patch)
        else:
            index[key]["properties"] = change["after"]
        if change.get("scope", "").startswith("Paired"):
            assert pending_components(prior) == pending_components(index[key]["properties"])
    for target in batch.get("approvals", []):
        for edge in target.get("observations", []):
            key, neighbor = tuple(target["key"]), tuple(edge["neighbor_key"])
            assert (edge_id(key, edge["side"]) == edge_id(neighbor, edge["neighbor_side"])
                    or editor_neighbor(key, edge["side"]) == (neighbor, edge["neighbor_side"]))
            for k, side in ((key, edge["side"]), (neighbor, edge["neighbor_side"])):
                assert index[k]["properties"]["hexsides"][str(side)][edge["field"]] == edge["value"]
        if "paired" not in target:
            continue
        key = tuple(target["key"])
        for edge in target["paired"]:
            neighbor = tuple(edge["neighbor_key"])
            assert (edge_id(key, edge["side"]) == edge_id(neighbor, edge["neighbor_side"])
                    or editor_neighbor(key, edge["side"]) == (neighbor, edge["neighbor_side"]))
            for k, side in ((key, edge["side"]), (neighbor, edge["neighbor_side"])):
                assert index[k]["properties"]["hexsides"][str(side)]["border"] == edge["label"]
    network["connections"].extend(batch.get("added_connections", ()))
    return terrain, network


def main():
    name = "campaign-review-20261127-blind-15197-"
    batch_paths = sorted(Path("map_batches").glob(f"{name}*.json"))
    batch_paths.extend(sorted(Path("map_batches").glob("campaign-review-20261127-target14197-blind-15197-*.json")))
    batch_paths.extend(sorted(ROOT.glob("*signoffs.json")))
    terrain_path, transport_path = Path("map_terrain.json"), Path("map_transport.json")
    raw, links = terrain_path.read_bytes(), transport_path.read_bytes()
    live, live_network = json.loads(raw), json.loads(links)
    by_before = {}
    checked_artwork = {}
    for source in batch_paths:
        batch = json.loads(source.read_bytes())
        if "edits" not in batch:
            continue
        verify_artwork_references(batch, checked_artwork)
        with ZipFile(batch["backup"]) as archive:
            assert archive.testzip() is None
            saved_terrain = archive.read(terrain_path.name)
            saved_transport = archive.read(transport_path.name)
        old, old_network = json.loads(saved_terrain), json.loads(saved_transport)
        before_id = sha256(saved_terrain).hexdigest()
        if "terrain_sha256" in batch:
            assert before_id == batch["terrain_sha256"]
        if "transport_sha256" in batch:
            assert sha256(saved_transport).hexdigest() == batch["transport_sha256"]
        assert before_id not in by_before
        by_before[before_id] = (source, batch, old, old_network)
    frozen_file = ROOT / "frozen-observations.json"
    frozen_bytes = frozen_file.read_bytes()
    frozen_hash = sha256(frozen_bytes).hexdigest()
    assert frozen_hash == (ROOT / "frozen-observations.sha256").read_text().split()[0]
    frozen = json.loads(frozen_bytes)
    assert sha256(Path("reference/charts/UICFB.pdf").read_bytes()).hexdigest() == frozen["legend_sha256"]
    sample_raw = Path(frozen["sample"]).read_bytes()
    assert sha256(sample_raw).hexdigest() == frozen["sample_sha256"]
    assert all(sha256(Path(p).read_bytes()).hexdigest() == h for p, h in frozen["board_artwork_sha256"].items())
    assert all(sha256((ROOT / p).read_bytes()).hexdigest() == h for p, h in frozen["sheet_sha256"].items())
    first_hash = json.loads(sample_raw)["terrain_sha256"]
    cells = set(campaign_cells(Path("assets/maps")))
    source, batch, original, original_network = by_before.pop(first_hash)
    first_connection_count = len(original_network["connections"])
    start = counts(original, cells)
    chain = []
    while True:
        assert counts(original, cells) == batch["before"]
        before_connections = len(original_network["connections"])
        occupied = {(canonical_hex_key(c[f"{end}_key"]), c[f"{end}_side"])
                    for c in original_network["connections"] for end in ("source", "target")}
        updated, network = replay(original, original_network, batch)
        assert counts(updated, cells) == batch["after"]
        for link in network["connections"][before_connections:]:
            a, b = (tuple(link[e + "_key"]) for e in ("source", "target"))
            j, k = (link[e + "_side"] for e in ("source", "target"))
            assert a in cells and b in cells and a != b
            assert edge_id(a, j) == edge_id(b, k) or editor_neighbor(a, j) == (b, k), link
            assert (a, j) not in occupied and (b, k) not in occupied, link
            occupied.update(((a, j), (b, k)))
        chain.append(dict(evidence=str(source), backup=batch["backup"], before=batch["before"],
                          after=batch["after"], edited_records=len(batch["edits"]),
                          appended_routes=len(network["connections"]) - before_connections,
                          deferred=batch.get("deferred", [])))
        if not by_before:
            assert updated == live and network == live_network
            break
        matches = [(h, entry) for h, entry in by_before.items() if entry[2] == updated and entry[3] == network]
        assert len(matches) == 1, (source, [str(v[0]) for v in by_before.values()])
        before_id, (source, batch, original, original_network) = matches[0]
        del by_before[before_id]
    records = {canonical_hex_key(r["key"]): r["properties"] for r in live["hexes"]}
    assert len(records) == len(live["hexes"])
    pending_count = Counter()
    groups = defaultdict(lambda: defaultdict(list))
    for k in sorted(cells):
        pending = ", ".join(n for n, missing in pending_components(records.get(k, {})).items() if missing)
        pending_count[pending or "complete"] += 1
        if pending:
            groups[pending][f"{k[0]} / {k[1]}"].append(k[2:])
    assert terrain_path.read_bytes() == raw and transport_path.read_bytes() == links
    final = counts(live, cells)
    assert final["fully_verified"] == pending_count["complete"]
    target = start["fully_verified"] + 1000
    sample = {tuple(r["key"]) for r in frozen["observations"]}
    sample_pending = [{"key": key, "pending": pending_components(records.get(key, {}))}
                      for key in sorted(sample)]
    remaining_deferrals = defaultdict(list)
    for step in chain:
        for row in step["deferred"]:
            if not isinstance(row, dict) or "key" not in row:
                continue
            key = tuple(row["key"])
            if key in cells and any(pending_components(records.get(key, {})).values()):
                remaining_deferrals[key].append(dict(evidence=step["evidence"],
                                                     reasons=row.get("reasons", row.get("reason"))))
    atomic(ROOT / "remaining-deferrals.json", encoded([
        dict(key=key, pending=pending_components(records.get(key, {})), review_attempts=details)
        for key, details in sorted(remaining_deferrals.items())
    ]))
    queue = dict(terrain_sha256=sha256(raw).hexdigest(), totals=pending_count,
                 coordinate_order=["column", "row"], groups=groups)
    atomic(Path("AI/verification-queue.json"), encoded(queue))
    report = dict(start=start, final=final, target=target, gap=max(0, target - final["fully_verified"]),
                  gain=final["fully_verified"] - start["fully_verified"],
                  records_outside_playable=len(set(records) - cells), queue=pending_count, chain=chain,
                  terrain_sha256=sha256(raw).hexdigest(), transport_sha256=sha256(links).hexdigest(),
                  frozen_sha256=frozen_hash, first_connection_count=first_connection_count,
                  connection_count=len(live_network["connections"]),
                  checked_artwork_references=len(checked_artwork),
                  unresolved_batch_deferral_keys=len(remaining_deferrals),
                  sample_pending=sample_pending)
    atomic(ROOT / "integrity-recount.json", encoded(report))
    print(json.dumps({k: v for k, v in report.items() if k not in ("chain", "sample_pending")}, indent=2))


if __name__ == "__main__":
    main()
