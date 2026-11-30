"""Read completed 15197-pass receipts into a board-local, in-memory evidence index."""
import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from audit_tools.review_training import edge_id
from audit_tools.transport_evidence import LABELS, RUN, checked_json, index_evidence
from maps.campaign_grid_definitions import barbarossa_grids


def load_review_evidence(root, board):
    inputs = json.loads((root / RUN / "inputs.json").read_bytes())
    freeze = json.loads((root / RUN / "freeze.json").read_bytes())
    artwork = Path("assets/maps") / barbarossa_grids[board]["filename"]
    art_hash = inputs["boards"][board]["sha256"]
    if sha256((root / artwork).read_bytes()).hexdigest() != art_hash:
        raise ValueError("Original board artwork changed")
    rows = checked_json(root / LABELS, inputs["hashes"][str(LABELS)])
    historical = index_evidence(rows["labels"], checked_json(root / RUN / "split.json", freeze["split"]),
                                json.loads((root / RUN / "post-evaluation-holds.json").read_bytes())["rows"])
    observations = defaultdict(list)
    receipts = sorted((root / "map_batches").glob("campaign-review-*-blind-15197-*.json"))
    for path in receipts:
        data = path.read_bytes()
        receipt_hash = sha256(data).hexdigest()
        batch = json.loads(data)
        if not batch.get("after") or not (root / batch["backup"]).is_file():
            raise ValueError(f"Incomplete receipt: {path.name}")
        if batch["source"] == "native_blind_transport_20261127":
            evidence = checked_json(root / batch["frozen_evidence"], batch["frozen_sha256"])
            for r in evidence["observations"]:
                if r["key"][0] != board:
                    continue
                art = r["artwork"]
                if Path(art["file"]) != artwork or evidence["board_artwork_sha256"][art["file"]] != art_hash:
                    raise ValueError("Frozen observation artwork mismatch")
                identity = edge_id(r["key"], r["side"])
                if json.loads(json.dumps(identity)) != r["physical_edge"]:
                    raise ValueError("Frozen physical edge mismatch")
                observations[identity].append(dict(key=r["key"], side=r["side"], label=r["observation"],
                    note=r.get("reason") or r.get("subtype_pending_reason") or r.get("visual_note", ""),
                    sheet=art["sheet"], panel=art["panel"], batch=path.name, receipt_sha256=receipt_hash))
        elif "artwork_observations" in batch:
            sheets = root / "audits/map_vision_pilot/blind-15197-review"
            for r in batch["artwork_observations"]:
                if r["key"][0] != board:
                    continue
                identity = edge_id(r["key"], r["side"])
                if (Path(r["artwork"]) != artwork or json.loads(json.dumps(identity)) != r["physical_edge"]
                        or sha256((sheets / r["sheet"]).read_bytes()).hexdigest() != r["sheet_sha256"]):
                    raise ValueError("Artwork observation source mismatch")
                observations[identity].append(dict(key=r["key"], side=r["side"], label=r["observation"],
                    note=r.get("reason") or r.get("subtype", ""), sheet=r["sheet"], panel=r["panel"],
                    batch=path.name, receipt_sha256=receipt_hash))
        elif batch["source"] == "native_single_component_20261127":
            if any("transport_review_status" in e["patch"] and
                   e["patch"]["transport_review_status"] != "Verified" for e in batch["edits"]):
                raise ValueError(f"Transport reopening needs reconciliation: {path.name}")
            edits = [e for e in batch["edits"] if e["key"][0] == board and
                     e["patch"].get("transport_review_status") == "Verified" and
                     e["before"].get("transport_review_status") != "Verified"]
            if not edits:
                continue
            manifest_path = root / batch["manifest"]
            manifest = json.loads(manifest_path.read_bytes())
            source = manifest["source_artwork"][board]
            if Path(source["file"]) != artwork or source["sha256"] != art_hash:
                raise ValueError("Reviewed board artwork mismatch")
            with ZipFile(root / batch["backup"]) as archive:
                links = json.loads(archive.read("map_transport.json"))["connections"]
            if batch.get("removed_connections") or batch.get("connection_changes"):
                raise ValueError("Unsupported connection correction receipt")
            positive = {edge_id(c["source_key"], c["source_side"]) for c in links + batch.get("added_connections", [])}
            for e in edits:
                sheet = e["sheet"]
                panels = [p for p in manifest["sheets"][sheet] if p["panel"] == e["panel"] and p["key"] == e["key"]]
                if len(panels) != 1 or panels[0]["clipped"] or not panels[0]["pending"]["transport"]:
                    raise ValueError("Unmatched reviewed transport panel")
                if sha256((manifest_path.parent / sheet).read_bytes()).hexdigest() != e["sheet_sha256"]:
                    raise ValueError("Reviewed sheet changed")
                for side in range(6):
                    identity = edge_id(e["key"], side)
                    observations[identity].append(dict(key=e["key"], side=side,
                        label="Crossing" if identity in positive else "No crossing", note=e["note"],
                        sheet=sheet, panel=e["panel"], batch=path.name, receipt_sha256=receipt_hash))
        else:
            raise ValueError(f"Unsupported completed receipt: {path.name}")
        for deferred in batch.get("deferred", []):
            if deferred["key"][0] != board:
                continue
            for reason in deferred["reasons"]:
                if isinstance(reason, dict) and "side" in reason:
                    identity = edge_id(deferred["key"], reason["side"])
                    observations[identity].append(dict(key=deferred["key"], side=reason["side"],
                        label="Deferred", note=reason["reason"], batch=path.name, receipt_sha256=receipt_hash))
    for identity, records in observations.items():
        historical[identity] = merge_observations(historical.get(identity), records)
    return historical


def merge_observations(prior, records):
    labels = {r["label"] for r in records}
    reasons = list((prior or {}).get("reasons", []))
    if prior and "binary_label" in prior:
        labels.add(prior["binary_label"])
    if len(labels) != 1 or not labels <= {"Crossing", "No crossing"}:
        reasons.append("Conflicting or deferred observations require artwork review")
    result = dict(records=records, historical=prior)
    if reasons:
        result.update(state="withheld", reasons=reasons)
    else:
        result.update(state="reviewed observation", binary_label=labels.pop())
    return result
