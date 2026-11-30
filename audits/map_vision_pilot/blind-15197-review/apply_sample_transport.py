"""Preview and save transport-only approvals from the frozen artwork sample."""
import argparse
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from math import dist
from pathlib import Path
from zipfile import ZipFile

from PySide6.QtCore import QIODevice, QSaveFile

from audit_tools.auto_verify_water import save_mapping_with_backup
from audit_tools.campaign_review import campaign_cells
from audit_tools.complete_hex_pass import counts
from audit_tools.review_training import edge_id
from maps.hex_model import hex_vertices, nearest_hexside
from rapid_map_reviewer import canonical_hex_key, find_hex_at_campaign, hex_campaign_geometry


ROOT = Path(__file__).parent
SOURCE = "native_blind_transport_20261127"


def atomic(path, payload):
    save = QSaveFile(str(path))
    if not save.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(save.errorString())
    if save.write(payload) != len(payload) or not save.commit():
        raise OSError(save.errorString())


def encoded(document):
    return (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode()


def editor_neighbor(key, side):
    grid, x, y = hex_campaign_geometry(key)
    vertices = hex_vertices(grid, x, y)
    a, b = vertices[side], vertices[(side + 1) % 6]
    found = find_hex_at_campaign(a[0] + b[0] - x, a[1] + b[1] - y)
    if found is None:
        return None
    other = canonical_hex_key(found)
    if other == key:
        return None
    other_grid, ox, oy = hex_campaign_geometry(other)
    reverse, c, d = nearest_hexside(other_grid, ox, oy, x, y)
    back = find_hex_at_campaign(c[0] + d[0] - ox, c[1] + d[1] - oy)
    if back is None or canonical_hex_key(back) != key:
        return None
    # The editor allows small calibration shifts at region and board seams.
    # Require the edge vertices themselves to nearly coincide in both views.
    separation = min(max(dist(a, c), dist(b, d)), max(dist(a, d), dist(b, c)))
    if separation > .06 * dist(a, b):
        return None
    return other, reverse


def preview(frozen, terrain, network, playable, *, allow_calibrated_seams=False):
    records = {tuple(r["key"]): r["properties"] for r in terrain["hexes"]}
    assert len(records) == len(terrain["hexes"])
    peers = defaultdict(list)
    for key in playable:
        for side in range(6):
            peers[edge_id(key, side)].append((key, side))
    connections = defaultdict(list)
    for link in network["connections"]:
        for endpoint in ("source", "target"):
            key = canonical_hex_key(link[f"{endpoint}_key"])
            connections[key, link[f"{endpoint}_side"]].append(link)

    targets = defaultdict(list)
    for observation in frozen["observations"]:
        targets[tuple(observation["key"])].append(observation)
    edits, deferrals, additions = [], [], {}
    for key, rows in targets.items():
        assert key in playable and {r["side"] for r in rows} == set(range(6))
        props = records.get(key, {})
        failures, proposed = [], {}
        for row in rows:
            side = row["side"]
            identity = edge_id(key, side)
            peer = [end for end in peers[identity] if end != (key, side)]
            opposite = peer[0] if len(peer) == 1 else None
            if not peer and allow_calibrated_seams:
                calibrated = editor_neighbor(key, side)
                if calibrated is not None and calibrated[0] in playable:
                    opposite = calibrated
                    identity = tuple(sorted(((key, side), opposite)))
            incident = connections[key, side] + (connections[opposite] if opposite else [])
            label, subtype = row["observation"], row.get("subtype")
            reason = row.get("reason") or row.get("subtype_pending_reason")
            if label == "No crossing" and incident:
                reason = "Saved crossing conflicts with the visually empty side."
            if label == "Crossing" and subtype:
                if opposite is None:
                    reason = "No unique playable opposite endpoint from the calibrated grid."
                elif incident:
                    for link in incident:
                        ends = {(canonical_hex_key(link[f"{e}_key"]), link[f"{e}_side"])
                                for e in ("source", "target")}
                        if ends != {(key, side), opposite} or link["type"] != subtype:
                            reason = "Saved transport subtype or endpoint conflicts with artwork."
                elif any(records.get(end, {}).get("transport_review_status") == "Verified"
                         for end in (key, opposite[0])):
                    reason = "A verified transport record lacks the observed crossing."
                else:
                    proposed[identity] = dict(source_key=list(key), source_side=side,
                                              target_key=list(opposite[0]), target_side=opposite[1],
                                              type=subtype)
            if reason:
                failures.append(dict(side=side, reason=reason, existing_connections=incident))
        if failures:
            deferrals.append(dict(key=key, reasons=failures))
        elif props.get("transport_review_status") != "Verified":
            patch = dict(transport_review_status="Verified", transport_verification_source=SOURCE)
            edits.append(dict(key=key, before=deepcopy(props), patch=patch, new_record=key not in records))
            for identity, link in proposed.items():
                if identity in additions:
                    assert additions[identity]["type"] == link["type"]
                else:
                    additions[identity] = link
    return edits, deferrals, list(additions.values())


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--apply", action="store_true")
    args.add_argument("--seams", action="store_true")
    options = args.parse_args()
    terrain_path, transport_path = Path("map_terrain.json"), Path("map_transport.json")
    raw, links = terrain_path.read_bytes(), transport_path.read_bytes()
    terrain, network = json.loads(raw), json.loads(links)
    frozen_path = ROOT / "frozen-observations.json"
    frozen_bytes = frozen_path.read_bytes()
    checksum = sha256(frozen_bytes).hexdigest()
    assert checksum == (ROOT / "frozen-observations.sha256").read_text().split()[0]
    frozen = json.loads(frozen_bytes)
    assert sha256(Path(frozen["sample"]).read_bytes()).hexdigest() == frozen["sample_sha256"]
    for name, expected in {**frozen["board_artwork_sha256"],
                           **{str(ROOT / n): h for n, h in frozen["sheet_sha256"].items()}}.items():
        assert sha256(Path(name).read_bytes()).hexdigest() == expected, name
    playable = set(campaign_cells(Path("assets/maps")))
    edits, deferrals, additions = preview(
        frozen, terrain, network, playable, allow_calibrated_seams=options.seams
    )
    expected_terrain, expected_network = deepcopy(terrain), deepcopy(network)
    index = {tuple(r["key"]): r["properties"] for r in expected_terrain["hexes"]}
    for edit in edits:
        if edit["new_record"]:
            expected_terrain["hexes"].append(dict(key=list(edit["key"]), properties=edit["patch"]))
        else:
            index[edit["key"]].update(edit["patch"])
    expected_network["connections"].extend(additions)
    label = "sample-seams-h" if options.seams else "sample"
    preview_path = ROOT / ("seam-transport-preview.json" if options.seams else "transport-preview.json")
    backup = Path(f"mapping_backups/before-blind-15197-{label}-20261127.zip")
    batch = Path(f"map_batches/campaign-review-20261127-blind-15197-{label}.json")
    report = dict(source=SOURCE, frozen_sha256=checksum, frozen_evidence=str(frozen_path),
                  before=counts(terrain, playable), after=counts(expected_terrain, playable),
                  terrain_sha256=sha256(raw).hexdigest(), transport_sha256=sha256(links).hexdigest(),
                  edits=edits, deferred=deferrals, added_connections=additions, backup=str(backup),
                  allowed_reciprocal_calibrated_seams=options.seams)
    if options.apply:
        assert json.loads(preview_path.read_bytes()) == json.loads(encoded(report))
        assert edits and not batch.exists()
        save_mapping_with_backup(expected_terrain, terrain_path, transport_path, backup, raw, links)
        try:
            if additions:
                if transport_path.read_bytes() != links:
                    raise ValueError("Transport changed during save.")
                atomic(transport_path, encoded(expected_network))
        except (OSError, ValueError):
            if json.loads(terrain_path.read_bytes()) == expected_terrain:
                atomic(terrain_path, raw)
            raise
        assert json.loads(terrain_path.read_bytes()) == expected_terrain
        assert json.loads(transport_path.read_bytes()) == expected_network
        with ZipFile(backup) as archive:
            assert archive.testzip() is None
            assert archive.read(terrain_path.name) == raw and archive.read(transport_path.name) == links
        atomic(batch, encoded(report))
    else:
        atomic(preview_path, encoded(report))
    print(json.dumps({**{k: report[k] for k in ("before", "after", "backup")},
                      "approvals": len(edits), "deferrals": len(deferrals), "added_routes": len(additions)}))


if __name__ == "__main__":
    main()
