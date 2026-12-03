"""Recount the live batch chain and verify review snapshots byte for byte."""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.complete_hex_pass import counts
from audits.map_vision_pilot.target27078.native_coastal_absences import check_coastal_absences
from audits.map_vision_pilot.target27078.native_ferry_approaches import check_ferry_approaches
from audits.map_vision_pilot.target27078.native_navigation_hazards import (
    check_hazard_route_absences,
    check_navigation_hazards,
)
from audits.map_vision_pilot.target27078.native_transport_omissions import (
    check_native_transport_omissions,
    check_preserved_route_crossings,
)
from rapid_map_reviewer import canonical_hex_key

ROOT = Path("audits/map_vision_pilot/target27078")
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
    for field in ("starting_nation", "control", "weather_zone"):
        assert previous.get(field) == changes.get(field)
    protected = {
        "terrain": ("surface", "terrain", "terrain_review_status"),
        "details": ("hexsides", "settlement", "port", "review_status", "navigation_hazard"),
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


def check_directional_fortifications(receipt):
    """Require original evidence for every directional fortification field change."""
    expected = {}
    for approval in receipt.get('approvals', ()):
        key = tuple(approval['key'])
        for direction, proof in approval.get('reviewed_directional_fortifications', {}).items():
            assert proof['value'] == 'Fortifications' and len(proof['sources']) == 2
            near, far = proof['sources']
            assert tuple(near['key']) == key and near['side'] == int(direction)
            assert near['protected_bank'] == 'local' and far['protected_bank'] == 'opposite'
            assert tuple(far['key']) != key
            assert all(len(sample['teeth']) >= 3 and len(sample['native_strip_sha256']) == 64
                       for sample in proof['sources'])
            expected[(key, str(direction))] = proof['value']
    observed = {}
    for edit in receipt['edits']:
        key = tuple(edit['key'])
        before = edit['before']
        after = edit.get('after') or {**before, **edit.get('patch', {})}
        old_sides = before.get('hexsides', {})
        for direction, side in after.get('hexsides', {}).items():
            if (prior := old_sides.get(direction, {}).get('fortification')) == side.get('fortification'):
                if (key,direction) in expected:
                    assert prior == expected[(key,direction)]
                    observed[(key,direction)] = prior
                continue
            assert before.get('review_status') != 'Verified' and prior in (None, 'Unknown')
            observed[(key,direction)] = side['fortification']
    assert observed == expected


def validate_border_restorations(report, earlier_receipts):
    """Allow only exact reversals of this pass's false-positive border sides."""
    corrections = report.get("border_restorations", [])
    if not corrections:
        return
    assert report["before"] == report["after"]
    assert not report.get("approvals") and not report.get("added_connections")
    edits = {tuple(edit["key"]): edit for edit in report["edits"]}
    assert len(edits) == len(report["edits"])
    expected = {key: deepcopy(edit["before"]) for key, edit in edits.items()}
    corrected = set()
    for correction in corrections:
        source = Path(correction["introduced_by"])
        assert source in earlier_receipts
        file_check(source, correction["introduced_receipt_sha256"])
        introduction = json.loads(source.read_bytes())
        left, right = correction["endpoints"]
        key = tuple(left["key"])
        neighbor = tuple(right["key"])
        assert key != neighbor
        edge = {"side": left["side"], "neighbor_key": right["key"],
                "neighbor_side": right["side"], "label": correction["introduced_label"]}
        assert any(tuple(approval["key"]) == key and edge in approval["paired"]
                   for approval in introduction["approvals"])
        original_edits = {tuple(edit["key"]): edit for edit in introduction["edits"]}
        for endpoint in (left, right):
            endpoint_key, side = tuple(endpoint["key"]), str(endpoint["side"])
            assert (endpoint_key, side) not in corrected
            corrected.add((endpoint_key, side))
            original = original_edits[endpoint_key]
            assert pending_components(original["before"])["details"]
            before_side = original["before"].get("hexsides", {}).get(side, {})
            after_side = original["after"]["hexsides"][side]
            intended = expected[endpoint_key]["hexsides"][side]
            assert after_side["border"] == intended["border"] == correction["introduced_label"]
            if endpoint.get("had_field", True):
                assert before_side["border"] == endpoint["restored"] == "None"
                intended["border"] = endpoint["restored"]
            else:
                assert "border" not in before_side and endpoint["restored"] is None
                intended.pop("border")
    assert set(edits) == {key for key, _ in corrected}
    assert all(not edit["new_record"] and edit["after"] == expected[key]
               for key, edit in edits.items())


def validate_legacy_river_classes(report):
    river_types = {"Minor River", "Major River"}
    actual = {}
    edits = {tuple(edit["key"]): edit for edit in report["edits"]}
    for key, edit in edits.items():
        for side, before in edit["before"].get("hexsides", {}).items():
            after = edit.get("after", {}).get("hexsides", {}).get(side, before)
            old, new = before.get("waterway"), after.get("waterway")
            if old in river_types and new in river_types and old != new:
                actual[(key, int(side))] = (old, new)
    signed = {}
    source_hashes = {}
    for approval in report.get("approvals", []):
        for sample in approval.get("legacy_waterway_corrections", []):
            assert sample["original_import"] == "67acddb" and sample["pre_import"] == "8fc849c"
            endpoints = [(tuple(point["key"]), point["side"]) for point in sample["native_endpoints"]]
            assert len(endpoints) == 2 and endpoints[0][0] != endpoints[1][0]
            assert [list(k) for k, _ in endpoints] == sample["endpoint_keys"]
            assert endpoints[0][0] == tuple(approval["key"])
            assert any(tuple(edge["neighbor_key"]) == endpoints[1][0]
                       and edge["neighbor_side"] == endpoints[1][1] and edge["side"] == endpoints[0][1]
                       and edge["field"] == "waterway" and edge["value"] == sample["class"]
                       for edge in approval["observations"])
            art = sample["source_artwork"]
            assert source_hashes.setdefault(art["file"], art["sha256"]) == art["sha256"]
            for patch in sample["original_machine_fields"]:
                key, side = tuple(patch["key"]), patch["side"]
                assert (key, side) in endpoints
                prior = edits[key]["before"]
                assert prior["review_status"] == "Suggested" and not prior.get("details_verification_source")
                original = prior["hexsides"][str(side)]
                expected = {**original, "waterway": sample["class"]}
                assert original == patch["before_hexside"]
                assert sha256(json.dumps(original, sort_keys=True).encode()).hexdigest() == patch["original_hexside_sha256"]
                assert edits[key]["after"]["hexsides"][str(side)] == expected
                values = original["waterway"], sample["class"]
                assert signed.setdefault((key, side), values) == values
    assert signed == actual
    if signed:
        assert not report.get("added_connections")
        assert report["before"]["transport_verified"] == report["after"]["transport_verified"]
    for name, fingerprint in source_hashes.items():
        file_check(name, fingerprint)


def snapshot(path):
    with ZipFile(path) as checkpoint:
        return tuple(checkpoint.read(item.as_posix()) for item in PATHS)


def manual_boundary(before_path, after_path, keys):
    before, previous_graph = snapshot(before_path)
    after, revised_graph = snapshot(after_path)
    old, next_map = json.loads(before), json.loads(after)
    fields = Counter()
    old_props = {tuple(row["key"]): row["properties"] for row in old["hexes"]}
    new_props = {tuple(row["key"]): row["properties"] for row in next_map["hexes"]}
    for key in old_props.keys() | new_props.keys():
        old_values, new_values = old_props.get(key, {}), new_props.get(key, {})
        fields.update(field for field in old_values.keys() | new_values.keys()
                      if old_values.get(field) != new_values.get(field))
    earlier, later = counts(old, keys), counts(next_map, keys)
    report = dict(before_snapshot=str(before_path), after_snapshot=str(after_path),
                  terrain_before_sha256=digest(before), terrain_after_sha256=digest(after),
                  transport_before_sha256=digest(previous_graph), transport_after_sha256=digest(revised_graph),
                  changed_fields=fields, before=earlier, after=later,
                  gain=later["fully_verified"] - earlier["fully_verified"])
    return before, previous_graph, after, revised_graph, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path,
                        help="Read terrain, transport and queue from this saved checkpoint.")
    parser.add_argument("--output", type=Path, default=ROOT / "integrity-recount.json")
    parser.add_argument("--goal", type=int, choices=(27078,), default=27078)
    parser.add_argument("--rebase", action="append", default=[], nargs=2, type=Path,
                        metavar=("BEFORE", "AFTER"),
                        help="Link exact snapshots taken before and after an external edit window.")
    args = parser.parse_args()
    receipts = sorted(Path("map_batches").glob("campaign-review-20261202-target27078-*.json"))
    assert receipts
    source_files, evidence_hashes = {}, {}
    chain = {}
    queue_path = Path("AI/verification-queue.json")
    if args.snapshot:
        with ZipFile(args.snapshot) as checkpoint:
            current, network, queue_bytes = (
                checkpoint.read(path.as_posix()) for path in (*PATHS, queue_path)
            )
    else:
        current, network, queue_bytes = (path.read_bytes() for path in (*PATHS, queue_path))
    keys = set(campaign_cells(Path("assets/maps")))
    boundaries = {}
    for before_path, after_path in args.rebase:
        boundary = manual_boundary(before_path, after_path, keys)
        assert digest(boundary[0]) not in boundaries
        boundaries[digest(boundary[0])] = boundary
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
        for reference in r.get("reviews", []):
            evidence_hashes[Path(r["manifest"]).parent / reference["sheet"]] = reference["image_sha256"]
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
    baseline_path = Path("tmp/target27078/baseline-26078.zip")
    baseline_terrain, baseline_transport = snapshot(baseline_path)
    baseline = json.loads(baseline_path.with_suffix(".json").read_bytes())
    cursor = digest(baseline_terrain)
    assert cursor in chain and baseline["counts"]["fully_verified"] == 26078
    assert baseline["sha256"]["map_terrain.json"] == cursor
    assert baseline["sha256"]["map_transport.json"] == digest(baseline_transport)
    assert chain[cursor][1] == baseline_terrain and chain[cursor][2] == baseline_transport
    assert chain[cursor][0]["before"] == baseline["counts"]
    earlier_path = ROOT.parent / "target26807" / "integrity-recount.json"
    earlier_report = json.loads(earlier_path.read_bytes())
    assert baseline["counts"] == earlier_report["current"]
    old_path = Path("tmp/target26807/checkpoint-26078-interim.zip")
    previous_terrain, previous_graph = snapshot(old_path)
    assert baseline_terrain == previous_terrain
    assert digest(previous_graph) == earlier_report["transport_sha256"]
    previous_links = json.loads(previous_graph)["connections"]
    baseline_links = json.loads(baseline_transport)["connections"]
    assert baseline_links[:len(previous_links)] == previous_links
    assert baseline_transport == previous_graph
    before = None
    encountered = []
    earlier_receipts = set()
    while cursor in chain or cursor in boundaries:
        if cursor in boundaries:
            old, old_graph, new, new_graph, boundary_report = boundaries.pop(cursor)
            assert expected == old and expected_network == old_graph
            expected, expected_network = new, new_graph
            cursor = digest(new)
            encountered.append(boundary_report)
            continue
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
        validate_border_restorations(r, earlier_receipts)
        validate_legacy_river_classes(r)
        check_directional_fortifications(r)
        check_native_transport_omissions(r, data)
        if r.get("native_preserved_or_omitted_crossings") or r.get("native_preserved_or_omitted_road_crossings"):
            check_preserved_route_crossings(r, data, json.loads(graph))
        check_navigation_hazards(r)
        check_coastal_absences(r)
        check_ferry_approaches(r)
        if r.get("native_hazard_no_route_proof"):
            check_hazard_route_absences(r, json.loads(graph))
        if before is None:before = r["before"]
        raw_rows = {tuple(item["key"]):item for item in data["hexes"]}
        for edit in r["edits"]:
            k = tuple(edit["key"])
            assert k in keys and k == canonical_hex_key(k)
            previous = raw_rows.get(k,{}).get("properties",{})
            assert previous == edit["before"]
            changes = edit.get("after") if "after" in edit else {**previous, **edit["patch"]}
            if not r.get("border_restorations"):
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
        earlier_receipts.add(path)
    assert not chain and not boundaries and expected == current and before is not None
    assert initial_network is not None and expected_network == network
    current_network = json.loads(network)["connections"]
    original_transport_unchanged = current_network[:len(initial_network)] == initial_network
    external_graph_edits = any(r["transport_before_sha256"] != r["transport_after_sha256"] for r in encountered)
    assert original_transport_unchanged
    after = counts(json.loads(current),keys)
    def complete_set(raw):
        return {tuple(row["key"]) for row in json.loads(raw)["hexes"]
                if tuple(row["key"]) in keys
                and not any(pending_components(row["properties"]).values())}
    initial_complete, current_complete = map(complete_set, (baseline_terrain, current))
    gained = current_complete - initial_complete
    lost = initial_complete - current_complete
    assert not lost and len(gained) == after["fully_verified"] - before["fully_verified"]
    queue = json.loads(queue_bytes)
    assert queue["terrain_sha256"]==digest(current) and queue["totals"]["complete"]==after["fully_verified"]
    assert after["fully_verified"] <= args.goal
    report = dict(baseline=before,current=after,goal_complete=args.goal,
                  gain=after["fully_verified"]-before["fully_verified"],
                  remaining=args.goal-after["fully_verified"], receipts=restored,
                  verification_gain=sum(r["gain"] for r in restored), external_edits=encountered,
                  edited_unique_keys=len(edits_seen), art_sources_verified=len(source_files),
                  artwork_panels_verified=len(evidence_hashes), original_transport_unchanged=original_transport_unchanged,
                  archived_transport_records=len(initial_network),
                  appended_transport_records=sum(r["appended_transport_records"] for r in restored),
                  verified_baseline_archive=str(baseline_path),
                  gained=len(gained), lost=len(lost),
                  gained_by_board=Counter(key[0] for key in gained),
                  terrain_key_sha256=TERRAIN_KEY_SHA256,
                  current_terrain_sha256=digest(current), transport_sha256=digest(network))
    args.output.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()

