"""Replay the third campaign pass from exact backups and recount the live files."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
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
from rapid_map_reviewer import canonical_hex_key


def digest(blob):
    return sha256(blob).hexdigest()


def identity(terrain, transport):
    return digest(json.dumps((terrain, transport), sort_keys=True, separators=(",", ":")).encode())


def main():
    paths = Path("map_terrain.json"), Path("map_transport.json")
    live_raw = tuple(p.read_bytes() for p in paths)
    live = tuple(map(json.loads, live_raw))
    meta = json.loads((ROOT / "baseline.json").read_bytes())
    start_id = meta["terrain_sha256"], meta["transport_sha256"]
    batches, start = {}, None
    evidence = {}
    checks.ROOT = ROOT
    for source in sorted(Path("map_batches").glob("campaign-review-20261128-target17197-*.json")):
        batch = json.loads(source.read_bytes())
        checks.verify_artwork_references(batch, evidence)
        if batch.get("artwork_observations") and batch.get("signoffs"):
            plan = json.loads(Path(batch["signoffs"]).read_bytes())
            manifest = json.loads((ROOT / plan["manifest"]).read_bytes())
            checks.verify_artwork_references({"approvals": [
                dict(artwork=manifest["source_artwork"][r["key"][0]], sheet=r["sheet"],
                     sheet_sha256=r["sheet_sha256"]) for r in batch["artwork_observations"]
            ]}, evidence)
        with ZipFile(batch["backup"]) as archive:
            assert archive.testzip() is None
            blobs = tuple(archive.read(path.name) for path in paths)
        before = tuple(map(digest, blobs))
        assert before == (batch["terrain_sha256"], batch["transport_sha256"]), source
        terrain, transport = map(json.loads, blobs)
        head = identity(terrain, transport)
        assert head not in batches, source
        batches[head] = source, batch
        if before == start_id:
            assert start is None
            start = terrain, transport
    assert start is not None
    cells = set(campaign_cells(Path("assets/maps")))
    terrain, transport = start
    assert counts(terrain, cells) == meta["baseline"]
    outside = {tuple(r["key"]): r["properties"] for r in terrain["hexes"] if tuple(r["key"]) not in cells}
    first_links = len(transport["connections"])
    steps, deferred = [], defaultdict(list)
    native_deferrals = ROOT / "legacy-dry-observation-deferrals.json"
    if native_deferrals.exists():
        for row in json.loads(native_deferrals.read_bytes()):
            deferred[tuple(row["key"])].append(dict(evidence=str(native_deferrals), reasons=[row["reason"]]))
    while batches:
        source, batch = batches.pop(identity(terrain, transport))
        assert counts(terrain, cells) == batch["before"]
        for row in batch.get("deferred", []):
            if "key" in row:
                deferred[tuple(row["key"])].append(dict(evidence=str(source), reasons=row["reasons"]))
        first = len(transport["connections"])
        occupied = {(canonical_hex_key(link[end + "_key"]), link[end + "_side"])
                    for link in transport["connections"] for end in ("source", "target")}
        terrain, transport = checks.replay(terrain, transport, batch)
        for r in transport["connections"][first:]:
            a, b = ((tuple(r[end + "_key"]), r[end + "_side"]) for end in ("source", "target"))
            assert a[0] in cells and b[0] in cells and a[0] != b[0]
            assert editor_neighbor(*a) == b
            assert a not in occupied and b not in occupied
            occupied.update((a, b))
        after = counts(terrain, cells)
        assert after == batch["after"]
        steps.append(dict(evidence=str(source), backup=batch["backup"], before=batch["before"],
                          after=after, edits=len(batch["edits"]), links=len(transport["connections"])-first))
    assert (terrain, transport) == live
    assert tuple(path.read_bytes() for path in paths) == live_raw
    rows = {canonical_hex_key(r["key"]):r["properties"] for r in terrain["hexes"]}
    assert len(rows) == len(terrain["hexes"])
    assert outside == {key: props for key, props in rows.items() if key not in cells}
    totals, groups = Counter(), defaultdict(lambda: defaultdict(list))
    for key in sorted(cells):
        missing = ", ".join(n for n,p in pending_components(rows.get(key,{})).items() if p)
        totals[missing or "complete"] += 1
        if missing:
            groups[missing][f"{key[0]} / {key[1]}"].append(key[2:])
    current = counts(terrain, cells)
    pending_only = [dict(key=k, reasons=v, pending=pending_components(rows.get(k,{})))
                    for k,v in sorted(deferred.items()) if any(pending_components(rows.get(k,{})).values())]
    assert current["fully_verified"] == totals["complete"] and sum(totals.values()) == len(cells)
    terrain_hash, transport_hash = map(digest, live_raw)
    if "--refresh-queue" in sys.argv:
        atomic(Path("AI/verification-queue.json"), encoded(dict(terrain_sha256=terrain_hash,
               totals=totals, coordinate_order=["column","row"], groups=groups)))
    report = dict(start=meta["baseline"], final=current, target=meta["target"],
                  gain=current["fully_verified"]-meta["baseline"]["fully_verified"],
                  gap=max(0,meta["target"]-current["fully_verified"]), queue=totals, batches=len(steps),
                  terrain_sha256=terrain_hash, transport_sha256=transport_hash,
                  initial_connections=first_links, final_connections=len(transport["connections"]),
                  legend_sha256=digest(Path("reference/charts/UICFB.pdf").read_bytes()),
                  artwork_references=len(evidence), remaining_deferrals=len(pending_only),
                  elapsed_wall_seconds=(datetime.now(timezone.utc)-datetime.fromisoformat(meta["review_start_utc"])).total_seconds())
    atomic(ROOT / "integrity-recount.json", encoded({**report,"chain":steps}))
    atomic(ROOT / "remaining-deferrals.json", encoded(pending_only))
    print(json.dumps(report,indent=2))


if __name__ == "__main__":
    main()
