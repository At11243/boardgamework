"""Prepare save-workflow annotations from explicitly adjudicated river panels."""
import argparse
import json
from pathlib import Path


ROOT = Path(__file__).parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path)
    args = parser.parse_args()
    adjudication = json.loads(args.observations.read_bytes())
    manifest_name = adjudication.get("manifest", "river-reach-manifest.json")
    manifest = json.loads((ROOT / manifest_name).read_bytes())
    sheets, water, settlements = {}, {}, {}
    for sheet, selection in adjudication["sheets"].items():
        sheets[sheet], water[sheet] = [], {}
        indexes = {row["panel"]: row for row in manifest["sheets"][sheet]}
        for index, sides, *fields in selection:
            row = indexes[index]
            if row["clipped"] or str(index) in water[sheet] or not sides:
                raise ValueError(f"Invalid river decision for {sheet} panel {index}.")
            internal, international, future, *settlement = fields or ("", "", "")
            sheets[sheet].append([index, row["terrain"], "Land", internal, international, future])
            water[sheet][str(index)] = {side: "Minor River" for side in sides}
            if settlement:
                settlements.setdefault(sheet, {})[str(index)] = settlement[0]
    output = dict(batch=adjudication["batch"], manifest=manifest_name,
                  notes=adjudication["notes"], check_future_border=True,
                  sheets=sheets, waterways=water, settlements=settlements)
    if adjudication.get("transport_already_verified"):
        output["transport_already_verified"] = True
    path = args.observations.with_name(args.observations.stem + "-save.json")
    path.write_text(json.dumps(output, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
