"""Apply artwork-supported route links while respecting verified endpoints."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from apply_sample_transport import ROOT, atomic, encoded, preview
from audit_tools.auto_verify_water import save_mapping_with_backup
from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.complete_hex_pass import counts
from audit_tools.review_training import edge_id


BATCH_STEM = "campaign-review-20261127-blind-15197-"
BACKUP_STEM = "before-blind-15197-"
BACKUP_DATE = "20261127"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--land", action="store_true")
    parser.add_argument("--seams", action="store_true")
    parser.add_argument("--remaining-ferries", action="store_true")
    parser.add_argument("--open-water", type=Path)
    parser.add_argument("--woodland", type=Path)
    run = parser.parse_args()
    terrain_path, transport_path = Path("map_terrain.json"), Path("map_transport.json")
    raw, links = terrain_path.read_bytes(), transport_path.read_bytes()
    original, network = json.loads(raw), json.loads(links)
    records = {tuple(r["key"]): r["properties"] for r in original["hexes"]}
    if not (run.open_water or run.woodland):
        manifest = json.loads((ROOT / "new-single-manifest.json").read_bytes())
    track, broad_high, broad_low = "Track", "Broad Gauge High Cap RR", "Broad Gauge Low Cap RR"
    if run.land:
        name, source, preview_name = "land-routes-e", "native_land_route_corridor_20261127", "land-corridor-preview.json"
        selections = {
            "single-steppe-01.png": {
                1: (track, (0, 2)), 2: (broad_high, (0, 4)), 3: (track, (1, 5)),
                4: (track, (3, 5)), 5: (broad_high, (0, 3)), 7: (broad_high, (0, 4)),
                8: (track, (0, 3)), 9: (track, (0, 4)), 10: (track, (3, 5)), 11: (track, (1, 5)),
            },
            "single-mountain-01.png": {2: (track, (1, 3)), 5: (broad_low, (0, 2))},
        }
    else:
        name, source, preview_name = "ferries-b", "native_ferry_corridor_20261127", "ferry-corridor-preview.json"
        ferry_sides = {
            1: (0, 3), 2: (0, 4), 3: (0, 3), 4: (1, 4), 5: (1, 4),
            6: (0, 4), 7: (1, 4), 8: (0, 4), 9: (1, 4),
        }
        selections = {"single-lake-sea-03.png": {n: ("Ferry", sides) for n, sides in ferry_sides.items()}}
    if run.seams:
        name, source, preview_name = "route-seams-j", "native_route_seams_20261127", "route-seams-preview.json"
        selections = {
            "single-lake-sea-03.png": {9: ("Ferry", (1, 4))},
            "single-steppe-01.png": {3: (track, (1, 5)), 8: (track, (0, 3))},
        }
    if run.remaining_ferries:
        name, source, preview_name = "ferry-links-k", "native_ferry_corridor_20261127", "ferry-links-preview.json"
        routes = {
            "single-lake-sea-02.png": {
                32: (2, 5), 33: (3, 5), 34: (0, 3), 35: (0, 3),
                42: (1, 5), 43: (1, 4), 44: (0, 2), 45: (3, 5),
                46: (0, 2), 47: (2, 5), 48: (3, 5),
            },
            "single-lake-sea-03.png": {10: (0, 3), 11: (0, 3), 13: (2, 5), 14: (1, 5)},
        }
        selections = {sheet: {n: ("Ferry", sides) for n, sides in panels.items()}
                      for sheet, panels in routes.items()}
    if run.open_water:
        name, source, preview_name = "open-water-ferries-p", "native_open_water_ferry_20261128", "open-water-ferries-preview.json"
        signs = json.loads(run.open_water.read_bytes())
        if "batch" in signs:
            name = signs["batch"]
            preview_name = name + "-preview.json"
        manifest = json.loads((ROOT / signs.get("manifest", "open-water-nearby-manifest.json")).read_bytes())
        selections = {sheet: {int(n): ("Ferry", tuple(map(int, sides))) for n, sides in rows.items()}
                      for sheet, rows in signs["sheets"].items()}
    if run.woodland:
        name, source, preview_name = "woodland-routes-s", "native_woodland_routes_20261128", "woodland-routes-preview.json"
        signs = json.loads(run.woodland.read_bytes())
        if "batch" in signs:
            name, source = signs["batch"], "native_named_land_routes_20261128"
            preview_name = name + "-preview.json"
        manifest = json.loads((ROOT / signs.get("manifest", "ranked-visual-manifest.json")).read_bytes())
        selections = {sheet: {int(n): (read[0], tuple(map(int, read[1]))) for n, read in rows.items()}
                      for sheet, rows in signs["sheets"].items()}
    transport_only = bool(run.woodland and signs.get("transport_only"))
    decisions = []
    place_names = {}
    terrain_signoffs = {}
    for sheet, panels in selections.items():
        image_hash = sha256((ROOT / sheet).read_bytes()).hexdigest()
        for n, (route_type, crossings) in panels.items():
            row = manifest["sheets"][sheet][n - 1]
            key = tuple(row["key"])
            art = manifest["source_artwork"][key[0]]
            assert sha256(Path(art["file"]).read_bytes()).hexdigest() == art["sha256"]
            assert row["panel"] == n and not row["clipped"]
            props = records.get(key, {})
            if run.open_water:
                from audit_tools.preview_feature_free import has_positive_details
                assert not has_positive_details(props) and pending_components(props)["transport"]
                assert props.get("terrain") in (None, [], ["Lake/Sea"])
                assert props.get("surface") in (None, "Unknown", "", "Water")
            elif run.woodland:
                from audit_tools.preview_feature_free import has_positive_details
                if not transport_only:
                    assert not has_positive_details(props)
                pending = pending_components(props)
                assert pending["transport"] and (transport_only or pending["details"])
                checked_terrain = signs.get("terrain_signoffs", {}).get(sheet, {}).get(str(n))
                if pending["terrain"] and not transport_only:
                    assert checked_terrain and props.get("terrain") in (None, [], checked_terrain)
                    assert props.get("surface") in (None, "", "Unknown", "Land")
                    terrain_signoffs[key] = checked_terrain
                review = signs["sheets"][sheet][str(n)]
                place_names[key] = review[2], review[3] if len(review) > 3 else "Point of Interest"
            else:
                assert pending_components(props) == {"terrain": False, "details": False, "transport": True}
            for side in range(6):
                positive = side in crossings
                decision = dict(key=key, side=side, physical_edge=edge_id(key, side),
                                artwork=art["file"], sheet=sheet, panel=n, sheet_sha256=image_hash,
                                observation="Crossing" if positive else "No crossing")
                if positive:
                    decision["subtype"] = route_type[str(side)] if isinstance(route_type, dict) else route_type
                decisions.append(decision)
    paired = {}
    for decision in decisions:
        edge = decision["physical_edge"]
        label = decision["observation"], decision.get("subtype")
        if edge in paired and paired[edge] != label:
            raise ValueError(f"Shared route edge disagrees across targets: {decision}")
        paired[edge] = label
    cells = set(campaign_cells(Path("assets/maps")))
    edits, deferred, additions = preview(
        {"observations": decisions}, original, network, cells,
        allow_calibrated_seams=run.seams or run.remaining_ferries or bool(run.open_water or run.woodland)
    )
    expected, graph = deepcopy(original), deepcopy(network)
    index = {tuple(r["key"]): r["properties"] for r in expected["hexes"]}
    for change in edits:
        change["patch"]["transport_verification_source"] = source
        if run.open_water:
            pending = pending_components(change["before"])
            if pending["terrain"]:
                change["patch"].update(surface="Water", terrain=["Lake/Sea"], terrain_review_status="Verified",
                                       terrain_component_verification_source=source)
            if pending["details"]:
                change["patch"].update(review_status="Verified", details_verification_source=source)
        if run.woodland and not transport_only:
            change["patch"].update(review_status="Verified", details_verification_source=source)
            if change["key"] in terrain_signoffs:
                change["patch"].update(surface="Land", terrain=terrain_signoffs[change["key"]],
                                       terrain_review_status="Verified", terrain_component_verification_source=source)
            place, kind = place_names[change["key"]]
            if place:
                prior_settlement = change["before"].get("settlement") or {}
                change["patch"]["settlement"] = {**prior_settlement, "type": kind, "name": place}
        if change["new_record"]:
            index[change["key"]] = {}
            expected["hexes"].append(dict(key=list(change["key"]), properties=index[change["key"]]))
        index[change["key"]].update(change["patch"])
    graph["connections"].extend(additions)
    batch = Path(f"map_batches/{BATCH_STEM}{name}.json")
    backup = Path(f"mapping_backups/{BACKUP_STEM}{name}-{BACKUP_DATE}.zip")
    before, after = counts(original, cells), counts(expected, cells)
    completed = len(edits)
    if transport_only:
        completed = sum(pending_components(edit["before"]) ==
                        dict(terrain=False, details=False, transport=True) for edit in edits)
    assert after["fully_verified"] - before["fully_verified"] == completed
    report = dict(source=source, references=["UICFB PDF page 4"],
                  before=before, after=after, edits=edits, deferred=deferred,
                  added_connections=additions, backup=str(backup), artwork_observations=decisions,
                  terrain_sha256=sha256(raw).hexdigest(), transport_sha256=sha256(links).hexdigest())
    if run.open_water or run.woodland:
        report["review_notes"] = signs["notes"]
        report["signoffs"] = str(run.open_water or run.woodland)
    preview_path = ROOT / preview_name
    if run.apply:
        assert edits and not batch.exists() and preview_path.read_bytes() == encoded(report)
        save_mapping_with_backup(expected, terrain_path, transport_path, backup, raw, links)
        try:
            if additions:
                if transport_path.read_bytes() != links:
                    raise ValueError("Transport changed during save.")
                atomic(transport_path, encoded(graph))
        except (ValueError, OSError):
            if json.loads(terrain_path.read_bytes()) == expected:
                atomic(terrain_path, raw)
            raise
        assert json.loads(terrain_path.read_bytes()) == expected
        assert json.loads(transport_path.read_bytes()) == graph
        with ZipFile(backup) as archive:
            assert archive.testzip() is None
            assert archive.read(terrain_path.name) == raw and archive.read(transport_path.name) == links
        atomic(batch, encoded(report))
    else:
        atomic(preview_path, encoded(report))
    print(json.dumps(dict(approvals=len(edits), routes=len(additions), after=after,
                          deferred=deferred)))


if __name__ == "__main__":
    main()
