"""Apply only explicit visual confirmations from the CNN-screened review queue."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from audit_tools.auto_verify_water import save_mapping_with_backup
from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.preview_feature_free import ROOT, has_positive_details
from rapid_map_reviewer import canonical_hex_key

SOURCE = "cnn_screened_visual_20261127"


def plan_review(raw, links, manifest, pilot, decisions, *, source=SOURCE):
    if source not in (SOURCE, "native_completion_visual_20261127"):
        raise ValueError("Unsupported visual verification source.")
    if sha256(raw).hexdigest() != manifest["terrain_sha256"] or sha256(links).hexdigest() != manifest["transport_sha256"]:
        raise ValueError("Mapping changed since the visual review manifest.")
    data = json.loads(raw)
    records = {}
    for row in data["hexes"]:
        key = tuple(row["key"])
        if key != canonical_hex_key(key) or key in records:
            raise ValueError("Duplicate or noncanonical saved mapping key.")
        records[key] = row["properties"]
    candidates = {tuple(r["key"]): r for r in manifest["candidates"]}
    if len(candidates) != len(manifest["candidates"]):
        raise ValueError("Duplicate candidate keys.")
    approvals = [{"key": r["key"], "sheet": r["sheet"], "panel": r["panel"]}
                 for r in pilot["reviews"] if r["decision"] == "confirm_feature_free"]
    for sheet, decision in decisions.items():
        panels = {r["panel"]: r for r in manifest["sheets"][sheet]}
        selected = decision["verify"]
        if len(selected) != len(set(selected)) or not set(selected) <= panels.keys():
            raise ValueError("Invalid visual panel decisions.")
        approvals.extend({"key": panels[n]["key"], "sheet": sheet, "panel": n} for n in selected)
    linked = {canonical_hex_key(e[end + "_key"]) for e in json.loads(links)["connections"] for end in ("source", "target")}
    seen, edits = set(), []
    for approval in approvals:
        key = tuple(approval["key"])
        if key in seen or key not in candidates:
            raise ValueError("Duplicate or unproposed approval.")
        seen.add(key)
        props = records[key]
        missing = pending_components(props)
        candidate = candidates[key]
        if (missing != candidate["pending"] or missing["terrain"] or not any(missing.values())
                or props.get("terrain") != [candidate["terrain"]] or has_positive_details(props)
                or props.get("review_status") not in (None, "Unknown", "Suggested", "Verified")
                or props.get("transport_review_status") not in (None, "Unknown", "Verified")):
            raise ValueError(f"Review no longer eligible: {key}")
        if missing["transport"] and key in linked:
            raise ValueError("Existing transport link cannot be overwritten by an empty-crossing review.")
        patch = {}
        if missing["details"]:
            patch.update(review_status="Verified", details_verification_source=source)
        if missing["transport"]:
            patch.update(transport_review_status="Verified", transport_verification_source=source)
        edits.append({**approval, "before": deepcopy(props), "patch": patch})
        props.update(patch)
        if any(pending_components(props).values()):
            raise ValueError("Approval is not fully complete.")
    return data, edits


def apply_review(terrain, transport, manifest, pilot, decisions, backup, *, source=SOURCE):
    raw, links = terrain.read_bytes(), transport.read_bytes()
    data, edits = plan_review(raw, links, manifest, pilot, decisions, source=source)
    save_mapping_with_backup(data, terrain, transport, backup, raw, links)
    assert transport.read_bytes() == links
    assert json.loads(terrain.read_bytes()) == data
    with ZipFile(backup) as archive:
        assert archive.testzip() is None
        assert archive.read(terrain.name) == raw and archive.read(transport.name) == links
    return data, edits


def main():
    terrain, transport = Path("map_terrain.json"), Path("map_transport.json")
    raw, links = terrain.read_bytes(), transport.read_bytes()
    manifest = json.loads((ROOT / "verification-manifest.json").read_bytes())
    pilot = json.loads((ROOT / "pilot_visual_review.json").read_bytes())
    decisions = json.loads((ROOT / "cnn_visual_decisions.json").read_bytes())
    expected, edits = plan_review(raw, links, manifest, pilot, decisions)
    cells = set(campaign_cells(Path("assets/maps")))
    def count(data):
        records = {tuple(r["key"]): r["properties"] for r in data["hexes"]}
        return {"total": len(cells), **{n + "_verified": sum(not pending_components(records.get(k, {}))[n]
                for k in cells) for n in ("terrain", "details", "transport")},
                "fully_verified": sum(not any(pending_components(records.get(k, {})).values()) for k in cells)}
    before, after = count(json.loads(raw)), count(expected)
    if after["fully_verified"] - before["fully_verified"] != len(edits):
        raise ValueError("Completion gain differs from the explicit approved keys.")
    plan = {"source": SOURCE, "terrain_sha256": sha256(raw).hexdigest(), "transport_sha256": sha256(links).hexdigest(),
            "model_role": "Candidate screening only. Every applied key has direct visual signoff.", "edits": edits}
    (ROOT / "applied_visual_plan.json").write_text(json.dumps(plan, indent=2))
    backup = Path("mapping_backups/before-cnn-visual-pass-20261127.zip")
    saved, actual_edits = apply_review(terrain, transport, manifest, pilot, decisions, backup)
    assert actual_edits == edits and saved == expected
    assert set(tuple(r["key"]) for r in edits) <= cells
    report = {"before": before, "after": after, "newly_complete": len(edits),
              "prior_detail_reopenings": 41, "net_gain_against_initial_9976": after["fully_verified"] - 9976,
              "remaining_to_1000_net_goal": max(0, 10976 - after["fully_verified"]),
              "by_board": dict(Counter(r["key"][0] for r in edits)), "backup": str(backup),
              "saved_terrain_sha256": sha256(terrain.read_bytes()).hexdigest(),
              "unchanged_transport_sha256": sha256(links).hexdigest(),
              "whole_document_preservation_and_exact_backup_checks": "passed",
              "scope": "Terrain unchanged. Missing detail/transport statuses have explicit visual approvals; no CNN-only verification."}
    (ROOT / "verification_report.json").write_text(json.dumps(report, indent=2))
    Path("map_batches/campaign-review-20261127-cnn-visual.json").write_text(json.dumps({
        "status": "applied", "source": SOURCE, "report": str(ROOT / "verification_report.json"),
        "plan": str(ROOT / "applied_visual_plan.json"), **report}, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
