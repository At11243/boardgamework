"""Recount the live batch chain and verify review snapshots byte for byte."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.complete_hex_pass import counts
from rapid_map_reviewer import canonical_hex_key

ROOT = Path("audits/map_vision_pilot/target19197")
PATHS = Path("map_terrain.json"), Path("map_transport.json")
TERRAIN_KEY = Path("reference/charts/UICFB.pdf")
TERRAIN_KEY_SHA256 = "9dd5d18ce430eec5400f9d32abc329dc57d32a835dfb68585718abdb87f9daa4"


def digest(data):
    return sha256(data).hexdigest()


def file_check(file, expected):
    key = Path(file)
    assert key.is_file() and digest(key.read_bytes()) == expected, key


def check_preserved(previous, changes):
    assert previous.keys() <= changes.keys()
    protected = {
        "terrain": ("surface", "terrain", "terrain_review_status"),
        "details": ("hexsides", "settlement", "port", "review_status"),
        "transport": ("transport_review_status",),
    }
    for component, fields in protected.items():
        if not pending_components(previous)[component]:
            assert all(previous.get(field) == changes.get(field) for field in fields)
    for field, value in previous.items():
        if isinstance(value, dict):
            check_preserved_fields(value, changes[field])


def check_preserved_fields(previous, changes):
    assert previous.keys() <= changes.keys()
    for key, value in previous.items():
        if isinstance(value, dict):
            check_preserved_fields(value, changes[key])


def main():
    receipts = sorted(Path("map_batches").glob("campaign-review-20261129-target19197-*.json"))
    assert receipts
    source_files, evidence_hashes = {}, {}
    chain = {}
    network = PATHS[1].read_bytes()
    current = PATHS[0].read_bytes()
    keys = set(campaign_cells(Path("assets/maps")))
    expected = None
    expected_network = None
    initial_network = None
    edits_seen, restored = Counter(), []
    for receipt_path in receipts:
        r = json.loads(receipt_path.read_bytes())
        with ZipFile(r["backup"]) as backup:
            assert backup.testzip() is None
            initial = backup.read(PATHS[0].name)
            graph = backup.read(PATHS[1].name)
        assert r["transport_sha256"] == digest(graph)
        assert digest(initial) == r["terrain_sha256"]
        roots = r.get("source_artwork", {})
        for board, reference in roots.items():
            source_files[Path(reference["file"])] = reference["sha256"]
        for reference in r.get("approvals", []):
            source = reference["artwork"]
            source_files[Path(source["file"])] = source["sha256"]
            folder = Path(r["manifest"]).parent
            evidence_hashes[folder / reference["sheet"]] = reference["sheet_sha256"]
        for _, reference in r.get("reviewed_panels", {}).items():
            evidence_hashes[Path(reference["path"])] = reference["sha256"]
        if r.get("artwork_observations"):
            signs = Path(r["signoffs"])
            manifest = json.loads((signs.parent / json.loads(signs.read_bytes())["manifest"]).read_bytes())
            for reference in r["artwork_observations"]:
                source = manifest["source_artwork"][reference["key"][0]]
                source_files[Path(source["file"])] = source["sha256"]
                evidence_hashes[signs.parent / reference["sheet"]] = reference["sheet_sha256"]
        chain[r["terrain_sha256"]] = (r, initial, graph, receipt_path)
    file_check(TERRAIN_KEY, TERRAIN_KEY_SHA256)
    for file, checksum in (source_files | evidence_hashes).items():
        file_check(file, checksum)
    start = [key for key,(r,*_) in chain.items() if r["before"]["fully_verified"]==18197]
    assert len(start)==1
    cursor = start[0]
    prior_path = ROOT.parent / "target18197" / "integrity-recount.json"
    prior = json.loads(prior_path.read_bytes())
    assert cursor == prior["current_terrain_sha256"]
    assert digest(chain[cursor][2]) == prior["transport_sha256"]
    assert chain[cursor][0]["before"] == prior["current"]
    before = None
    while cursor in chain:
        r, initial, graph, path = chain.pop(cursor)
        if expected is not None:
            assert expected == initial
        if expected_network is not None:
            assert expected_network == graph
        else:
            initial_network = json.loads(graph)["connections"]
        expected_network = graph
        additions = r.get("added_connections", [])
        if additions:
            updated_graph = json.loads(graph)
            updated_graph["connections"].extend(additions)
            expected_network = (json.dumps(updated_graph, indent=2, ensure_ascii=False) + "\n").encode()
        data = json.loads(initial)
        assert counts(data,keys) == r["before"]
        if before is None:before = r["before"]
        raw_rows = {tuple(item["key"]):item for item in data["hexes"]}
        for edit in r["edits"]:
            k = tuple(edit["key"])
            assert k in keys and k == canonical_hex_key(k)
            previous = raw_rows.get(k,{}).get("properties",{})
            assert previous == edit["before"]
            changes = edit.get("after") if "after" in edit else {**previous, **edit["patch"]}
            check_preserved(previous, changes)
            if k not in raw_rows:
                raw_rows[k] = {"key":list(k), "properties":changes}
                data["hexes"].append(raw_rows[k])
            else:
                raw_rows[k]["properties"] = changes
            edits_seen[k] += 1
        for approved in r.get("approvals", []):
            key = tuple(approved["key"])
            for edge in approved.get("observations", []) + approved.get("paired", []):
                field = edge.get("field", "border")
                value = edge.get("value", edge.get("label"))
                endpoints = ((key, edge["side"]), (tuple(edge["neighbor_key"]), edge["neighbor_side"]))
                for endpoint, side in endpoints:
                    properties = raw_rows[endpoint]["properties"]
                    assert properties["hexsides"][str(side)][field] == value
        assert counts(data,keys) == r["after"]
        # Same bytes as atomic backup helper, which writes indent=2 JSON.
        encoded = json.dumps(data,indent=2,ensure_ascii=False)
        expected = encoded.replace("\n","\r\n").encode() if b"\r\n" in current else encoded.encode()
        cursor = digest(expected)
        restored.append(dict(receipt=str(path), backup=r["backup"], gain=r["after"]["fully_verified"]-r["before"]["fully_verified"],
                             terrain_sha256=cursor, appended_transport_records=len(additions)))
    assert not chain and expected == current and before is not None
    assert initial_network is not None and expected_network == network
    current_network = json.loads(network)["connections"]
    assert current_network[:len(initial_network)] == initial_network
    after = counts(json.loads(current),keys)
    queue = json.loads(Path("AI/verification-queue.json").read_bytes())
    assert queue["terrain_sha256"]==digest(current) and queue["totals"]["complete"]==after["fully_verified"]
    report = dict(baseline=before,current=after,goal_complete=19197,
                  gain=after["fully_verified"]-before["fully_verified"],
                  remaining=19197-after["fully_verified"], receipts=restored,
                  edited_unique_keys=len(edits_seen), art_sources_verified=len(source_files),
                  artwork_panels_verified=len(evidence_hashes), original_transport_unchanged=True,
                  archived_transport_records=len(initial_network),
                  appended_transport_records=len(current_network)-len(initial_network),
                  terrain_key_sha256=TERRAIN_KEY_SHA256,
                  current_terrain_sha256=digest(current), transport_sha256=digest(network))
    (ROOT/"integrity-recount.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
