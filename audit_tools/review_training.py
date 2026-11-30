"""Export component-scoped visual-review labels without changing saved mapping.

Whole-hex verification does not imply that every component was freshly read.
This exporter uses only explicit missing-component approvals in a frozen plan.
"""
from collections import Counter
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from audit_tools.campaign_review import pending_components
from audit_tools.terrain import region_for
from maps.hex_model import hex_center, hex_vertices
from rapid_map_reviewer import canonical_hex_key

EVALUATION = frozenset(("Map 8", "Map 11"))
CALIBRATION = frozenset(("Map 9",))


def role(board):
    return "evaluation" if board in EVALUATION else "calibration" if board in CALIBRATION else "training"


def edge_id(key, side):
    grid = region_for(key)["grid"]
    vertices = hex_vertices(grid, *hex_center(grid, *key[2:]))
    ends = sorted(tuple(round(v, 3) for v in vertices[i]) for i in (side, (side + 1) % 6))
    return (key[0], *ends)


def crossing_label(label):
    if label == "No crossing":
        return label
    if label in ("Crossing", "Rail", "Road/track", "Ferry", "Low Capacity Railway",
                 "High Capacity Railway", "Broad Gauge Low Cap RR", "Broad Gauge High Cap RR"):
        return "Crossing"
    return None


def validate_training_rows(rows):
    """Refuse mislabeled split roles or repeated physical edges before fitting."""
    seen = set()
    for row in rows:
        if row.get('kind') != 'transport' or row.get('label') not in ('Crossing', 'No crossing'):
            raise ValueError('Expected broad, adjudicated transport labels.')
        key, side = row['key'], row['side']
        if row.get('role') != role(key[0]):
            raise ValueError('Board role does not match the frozen evaluation split.')
        if not isinstance(side, int) or isinstance(side, bool) or side not in range(6) or tuple(key) != canonical_hex_key(key):
            raise ValueError('Invalid canonical edge identity.')
        identity = edge_id(key, side)
        if identity in seen:
            raise ValueError('Duplicate physical edge in training corpus.')
        seen.add(identity)


def export_reviews(plan):
    version = plan.get("version") or plan.get("source")
    if version not in ("native_artwork_visual_20261127", "cnn_screened_visual_20261127",
                       "native_completion_visual_20261127", "native_context_visual_20261127"):
        raise ValueError("Unsupported review-plan provenance.")
    labels, seen = [], set()
    for row in plan.get("rows", plan.get("edits", [])):
        key, before, patch = tuple(row["key"]), row["before"], row["patch"]
        if key != canonical_hex_key(key) or key in seen:
            raise ValueError("Review keys must be unique and canonical.")
        seen.add(key)
        if patch.get("transport_review_status") != "Verified":
            continue
        if before.get("transport_review_status") not in (None, "Unknown"):
            raise ValueError("Transport label cannot replace manual or completed review.")
        after = {**before, **patch}
        if any(pending_components(after).values()):
            raise ValueError("Reviewed hex is not complete.")
        for side in range(6):
            labels.append({"kind": "transport", "key": list(key), "side": side,
                           "label": "No crossing", "role": role(key[0]),
                           "context": after.get("surface", "Unknown"),
                           "terrain_context": "+".join(after.get("terrain") or ()),
                           "provenance": {"sheet": row["sheet"], "panel": row["panel"],
                                          "scope": row.get("scope", "explicit missing-component visual approval"),
                                          "plan_version": version}})
    return {"scope": "Only newly visually approved empty transport; no terrain labels inferred from completion.",
            "labels": labels}


def merge_labels(payloads):
    """Deduplicate both directions of shared edges; quarantine conflicting truth."""
    groups = {}
    for source, payload in payloads:
        for row in payload["labels"]:
            if row.get("kind") != "transport":
                continue
            label = crossing_label(row.get("label"))
            if label is None:
                continue
            key, side = tuple(row["key"]), row["side"]
            if not isinstance(side, int) or isinstance(side, bool) or side not in range(6) or canonical_hex_key(key) != key:
                raise ValueError(f"Invalid label identity in {source}.")
            groups.setdefault(edge_id(key, side), []).append({**row, "label": label, "label_source": source,
                                                            "role": role(key[0])})
    merged, conflicts = [], []
    for identity, rows in sorted(groups.items()):
        if len({r["label"] for r in rows}) != 1:
            conflicts.append({"edge": identity, "observations": rows})
        else:
            merged.append({**rows[0], "sources": sorted({r["label_source"] for r in rows})})
    return merged, conflicts


def main():
    root = Path("audits/map_vision_pilot")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=root / "verification-20261127/plan.json")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--snapshot", type=Path, help="Exact post-review ZIP snapshot; mapping is never restored or edited.")
    parser.add_argument("--output", type=Path, default=root / "cnn-resumed-20261127")
    parser.add_argument("--additional-reviewed-labels", type=Path, action="append", default=[],
                        help="Preserve older component-scoped reviewed batches in the baseline corpus.")
    args = parser.parse_args()
    output, plan_path = args.output, args.plan
    if (output / "new_transport_labels.json").exists():
        raise ValueError("Export already exists; choose a fresh --output to preserve the frozen labels.")
    report = json.loads((args.report or plan_path.parent / "report.json").read_bytes())
    if args.snapshot:
        with ZipFile(args.snapshot) as archive:
            terrain_bytes, transport_bytes = archive.read("map_terrain.json"), archive.read("map_transport.json")
    else:
        terrain_bytes, transport_bytes = Path("map_terrain.json").read_bytes(), Path("map_transport.json").read_bytes()
    if sha256(terrain_bytes).hexdigest() != report["saved_terrain_sha256"]:
        raise ValueError("Mapping changed since this reviewed batch; audit before exporting.")
    if sha256(transport_bytes).hexdigest() != report["unchanged_transport_sha256"]:
        raise ValueError("Transport changed since the reviewed batch; audit before exporting.")
    output.mkdir(parents=True, exist_ok=True)
    plan = json.loads(plan_path.read_bytes())
    exported = export_reviews(plan)
    exported["plan_sha256"] = sha256(plan_path.read_bytes()).hexdigest()
    (output / "new_transport_labels.json").write_text(json.dumps(exported, indent=2))
    names = ("visual_labels.json", "cnn_map5_challenge_labels.json", "map12_training_labels.json",
             "overlay_hard_negatives.json", "land_lettering_training.json", "land_lettering_holdout.json",
             "crossing_alignment_training.json", "map11_alignment_pilot_labels.json",
             "map11_visual_labels.json", "coastal_map11_labels.json", "agreement_map9_labels.json",
             "agreement_map9_enriched_labels.json", "frozen_followup_transport_labels.json",
             "rail_subtype_visual_labels.json", "rail_detail_followup_labels.json")
    payloads = [(name, json.loads((root / name).read_bytes())) for name in names]
    payloads.extend((str(path), json.loads(path.read_bytes())) for path in args.additional_reviewed_labels)
    old, old_conflicts = merge_labels(payloads)
    combined, conflicts = merge_labels([*payloads, ("review_20261127", exported)])
    for name, rows in (("baseline", old), ("expanded", combined)):
        (output / (name + "_labels.json")).write_text(json.dumps({"labels": rows}, indent=2))
    summary = {"exported_edges": len(exported["labels"]), "reviewed_hexes": len(exported["labels"]) // 6,
               "baseline_unique_edges": len(old), "expanded_unique_edges": len(combined),
               "baseline_conflicts": old_conflicts, "expanded_conflicts": conflicts,
               "splits": {r: dict(Counter(row["label"] for row in combined if row["role"] == r))
                          for r in ("training", "calibration", "evaluation")},
               "evaluation_note": "Board-held-out development evaluation; these boards have been inspected previously."}
    (output / "dataset_report.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps({k: v if "conflicts" not in k else len(v) for k, v in summary.items()}, indent=2))


if __name__ == "__main__":
    main()
