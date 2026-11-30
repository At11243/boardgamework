"""Correct three Sandy Desert approvals from this pass after comparing UICFB p4."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from apply_sample_transport import ROOT, atomic, encoded
from audit_tools.auto_verify_water import save_mapping_with_backup
from audit_tools.campaign_review import campaign_cells
from audit_tools.complete_hex_pass import counts


def main():
    terrain, transport = Path("map_terrain.json"), Path("map_transport.json")
    raw, links = terrain.read_bytes(), transport.read_bytes()
    old = json.loads(raw)
    updated = deepcopy(old)
    records = {tuple(r["key"]): r["properties"] for r in updated["hexes"]}
    batches = Path("map_batches")
    previous = json.loads((batches / "campaign-review-20261127-blind-15197-inland_ground_aj.json").read_bytes())
    reviewed = {tuple(edit["key"]): edit for edit in previous["edits"]}
    manifest = json.loads((ROOT / "arid-class-manifest.json").read_bytes())
    sheet = "arid-class-sandy desert-01.png"
    sheet_hash = sha256((ROOT / sheet).read_bytes()).hexdigest()
    changes = []
    for panel in (6, 7, 15):
        art = manifest["sheets"][sheet][panel - 1]
        key = tuple(art["key"])
        source = manifest["source_artwork"][key[0]]
        assert sha256(Path(source["file"]).read_bytes()).hexdigest() == source["sha256"]
        prior = deepcopy(records[key])
        assert prior["terrain"] == ["Sandy Desert"] and prior["terrain_review_status"] == "Verified"
        assert prior == reviewed[key]["after"]
        assert reviewed[key]["before"].get("terrain_review_status") != "Verified"
        patch = dict(terrain=["Salt Marsh"], terrain_component_verification_source="native_salt_marsh_correction_20261128")
        records[key].update(patch)
        changes.append(dict(key=key, before=prior, patch=patch, sheet=sheet, panel=panel,
                            sheet_sha256=sheet_hash, artwork=source, new_record=False))
    cells = set(campaign_cells(Path("assets/maps")))
    start, end = counts(old, cells), counts(updated, cells)
    assert start == end
    batch = batches / "campaign-review-20261127-blind-15197-salt-marsh-correction-aq.json"
    backup = Path("mapping_backups/before-blind-15197-salt-marsh-correction-aq-20261128.zip")
    assert not batch.exists() and not backup.exists()
    report = dict(before=start, after=end, backup=str(backup), edits=changes,
                  terrain_sha256=sha256(raw).hexdigest(), transport_sha256=sha256(links).hexdigest(),
                  reason="Repeated pale reed tufts match Salt Marsh in UICFB PDF page 4 and on original Map 12. "
                         "Original Sandy Desert signoffs are retained in the batch history. Details and transport "
                         "have separate evidence and the three terrain readings remain verified.")
    save_mapping_with_backup(updated, terrain, transport, backup, raw, links)
    assert json.loads(terrain.read_bytes()) == updated and transport.read_bytes() == links
    with ZipFile(backup) as archive:
        assert archive.testzip() is None and archive.read(terrain.name) == raw
        assert archive.read(transport.name) == links
    atomic(batch, encoded(report))
    print(json.dumps(dict(after=end, corrections=len(changes), backup=str(backup))))


if __name__ == "__main__":
    main()
