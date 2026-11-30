"""Keep only enough artwork-approved detail rows to reach the live target."""
import json
from pathlib import Path


ROOT = Path(__file__).parent


def main():
    reviewed = json.loads((ROOT / "river-crossing-details-ak-save.json").read_bytes())
    preview = json.loads((ROOT / "river_crossing_details_ak-preview.json").read_bytes())
    target = json.loads((ROOT / "second-pass-baseline.json").read_bytes())["target"]
    gap = target - preview["before"]["fully_verified"]
    approvals = preview["approvals"]
    if not 0 < gap <= len(approvals):
        raise ValueError(f"Need {gap} completions but preview approved {len(approvals)}.")
    chosen = {(row["sheet"], row["panel"]) for row in approvals[:gap]}
    reviewed["batch"] = "river_crossing_closing_al"
    reviewed["notes"] += (
        " The closing detail save selects only the outstanding canonical completions. "
        "The full reviewed preview retains the other approved and deferred details."
    )
    reviewed["transport_already_verified"] = True
    reviewed["sheets"] = {
        sheet: [row for row in rows if (sheet, row[0]) in chosen]
        for sheet, rows in reviewed["sheets"].items()
        if any((sheet, row[0]) in chosen for row in rows)
    }
    with (ROOT / "river-crossing-closing-al.json").open("x", encoding="utf-8") as f:
        json.dump(reviewed, f, indent=2)


if __name__ == "__main__":
    main()
