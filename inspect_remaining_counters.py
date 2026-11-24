import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from collections import Counter, defaultdict
import json
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QListWidgetItem
from counters.unit_editor import UnitEditor, project_dir


def main():
    app = QApplication.instance() or QApplication([])

    def_path = project_dir / "assets" / "counters" / "unit_definitions.json"
    cat_path = project_dir / "assets" / "counters" / "counter_catalog.json"

    definitions = json.loads(def_path.read_text(encoding="utf-8"))["definitions"]
    catalog = json.loads(cat_path.read_text(encoding="utf-8"))["counter_types"]

    editor = UnitEditor()
    in_progress = {}
    issue_counts = Counter()
    by_category_nation = Counter()
    ready_zero_issues = []

    try:
        for uid, data in sorted(definitions.items()):
            status = data.get("review_status", "Unreviewed")
            if status == "Verified":
                continue

            cat_entry = catalog.get(uid, {})
            editor.dirty = False
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, uid)
            editor.show_definition(item, None)
            issues = editor.definition_issues()

            for iss in issues:
                issue_counts[iss] += 1

            cat = data.get("counter_category", "Unknown")
            nat = data.get("nationality", "Unknown")
            by_category_nation[f"{nat} | {cat} | {data.get('unit_type', 'Unknown')}"] += 1

            if not issues:
                ready_zero_issues.append(uid)

            # Store a compact summary of every remaining counter for AI classification
            in_progress[uid] = {
                "name": cat_entry.get("name", ""),
                "palette": cat_entry.get("palette", []),
                "image_count": len(cat_entry.get("image_paths", [])),
                "image_names": cat_entry.get("image_names", []),
                "designation": data.get("designation"),
                "category": cat,
                "nationality": nat,
                "service": data.get("service"),
                "unit_type": data.get("unit_type"),
                "unit_size": data.get("unit_size"),
                "front_image": data.get("front_image"),
                "back_image": data.get("back_image"),
                "back_appearance": data.get("back_appearance"),
                "ground": data.get("ground"),
                "aircraft": data.get("aircraft"),
                "naval": data.get("naval"),
                "commander": data.get("commander"),
                "faces": data.get("faces"),
                "editor_issues": issues,
                "notes": data.get("notes", "")[:300],
            }
    finally:
        editor.dirty = False
        editor.close()

    summary = {
        "total_definitions": len(definitions),
        "remaining_count": len(in_progress),
        "zero_editor_issues_count": len(ready_zero_issues),
        "issue_breakdown": dict(issue_counts.most_common()),
        "top_groups": dict(by_category_nation.most_common(50)),
        "records": in_progress,
    }

    out_path = Path("remaining_counters_dump.json")
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Done! Created {out_path} ({out_path.stat().st_size / 1024:.1f} KB)")
    print(f"Remaining counters: {len(in_progress)}")
    print(f"Zero editor completeness issues: {len(ready_zero_issues)}")
    print("Top editor issues:")
    for k, v in issue_counts.most_common(15):
        print(f"  {v:4d}x : {k}")


if __name__ == "__main__":
    main()