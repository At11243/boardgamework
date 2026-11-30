"""Look up prior binary transport artwork observations from either end of an edge.

Run python -m audit_tools.transport_evidence "Map 8" FB-PF 33 61.
The historical corpus is frozen. Reconcile evidence with current artwork and
later review decisions before use. This command only prints to stdout.
"""
import argparse
import json
from hashlib import sha256
from pathlib import Path

from audit_tools.review_training import edge_id, validate_training_rows
from maps.campaign_grid_definitions import barbarossa_grids

ROOT = Path("audits/map_vision_pilot")
RUN = ROOT / "crossing-challenger-14197"
LABELS = ROOT / "target14197/merged-transport-labels.json"


def index_evidence(rows, screening, holds):
    validate_training_rows(rows)
    if len(rows) != len(screening):
        raise ValueError("Corpus membership changed")
    held = {}
    for hold in holds:
        held[edge_id(hold["key"], hold["side"])] = hold["reason"]
    index = {}
    for i, (row, status) in enumerate(zip(rows, screening, strict=True)):
        if (status["i"], status["key"], status["side"], status["label"]) != (
                i, row["key"], row["side"], row["label"]):
            raise ValueError("Screening membership changed")
        identity = edge_id(row["key"], row["side"])
        # Preserve every exclusion conservatively, including image duplication.
        reasons = list(status["reasons"])
        if identity in held:
            reasons.append(held[identity])
        entry = {"observed_from": row["key"], "observed_side": row["side"],
                 "sources": row["sources"], "provenance": row.get("provenance"),
                 "state": "withheld" if reasons else "historical observation"}
        if reasons:
            entry["reasons"] = reasons
        else:
            entry["binary_label"] = row["label"]
        index[identity] = entry
    return index


def lookup(index, key):
    return [dict(side=side, **index.get(edge_id(key, side), {"state": "no observation"}))
            for side in range(6)]


def checked_json(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"Frozen input changed: {path}")
    return json.loads(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", choices=sorted(barbarossa_grids))
    parser.add_argument("region")
    parser.add_argument("column", type=int)
    parser.add_argument("row", type=int)
    args = parser.parse_args()
    key = [args.board, args.region, args.column, args.row]
    inputs = json.loads((RUN / "inputs.json").read_bytes())
    freeze = json.loads((RUN / "freeze.json").read_bytes())
    board = inputs["boards"][args.board]
    if sha256(Path(board["path"]).read_bytes()).hexdigest() != board["sha256"]:
        raise ValueError("Board artwork has changed")
    rows = checked_json(LABELS, inputs["hashes"][str(LABELS)])["labels"]
    screening = checked_json(RUN / "split.json", freeze["split"])
    holds = json.loads((RUN / "post-evaluation-holds.json").read_bytes())["rows"]
    print(json.dumps({"module": "Barbarossa", "key": key, "artwork_sha256": board["sha256"],
                      "corpus_sha256": inputs["hashes"][str(LABELS)],
                      "scope": "Historical binary transport evidence through target14197 only",
                      "sides": lookup(index_evidence(rows, screening, holds), key)}, indent=2))


if __name__ == "__main__":
    main()
