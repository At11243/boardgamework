"""Retry the original Wadi adjudications on reciprocal calibrated seam edges."""
import argparse
import json
from pathlib import Path
import runpy
import sys

from apply_sample_transport import ROOT, editor_neighbor
import audit_tools.review_training as training


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    previous = json.loads((ROOT / "wadi-decisions-v.preview.json").read_bytes())
    source = json.loads((ROOT / "wadi-decisions-v.json").read_bytes())
    seams = {(r["sheet"], r["panel"]): r for r in previous["deferred"]
             if r["reasons"] and all("no unique canonical" in s for s in r["reasons"])}
    overrides = {}
    for target in seams.values():
        for reason in target["reasons"]:
            side = int(reason.partition(":")[0].split()[-1])
            key = tuple(target["key"])
            other = editor_neighbor(key, side)
            if other is None:
                continue
            identity = ("calibrated-seam", *sorted(((key, side), other)))
            for end in ((key, side), other):
                if end in overrides:
                    assert overrides[end] == identity
                overrides[end] = identity
    reviewed = []
    for review in source["reviews"]:
        observations = [r for r in review["observations"] if (review["sheet"], r["panel"]) in seams]
        if observations:
            reviewed.append({**review, "observations": observations})
    source.update(batch="blind-15197-wadi-seams-y", reviews=reviewed,
                  review_notes=source["review_notes"] + " Reciprocal calibrated seams were checked by the editor geometry and the original observations were retained.")
    decisions = ROOT / "wadi-seam-decisions-y.json"
    decisions.write_text(json.dumps(source, indent=2))
    ordinary_id = training.edge_id

    def calibrated_id(key, side):
        return overrides.get((tuple(key), side)) or ordinary_id(key, side)

    training.edge_id = calibrated_id
    workflow = str(ROOT.parent / "save_target_wadi.py")
    sys.argv = [workflow, str(decisions)] + (["--apply"] if args.apply else [])
    runpy.run_path(workflow, run_name="__main__")


if __name__ == "__main__":
    main()
