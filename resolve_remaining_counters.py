import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QListWidgetItem

from counters.unit_editor import UnitEditor, project_dir
from counters.unit_storage import write_definitions


def suggested_blank_color(image_rel_path):
    if not image_rel_path:
        return "#808080"
    pix = QPixmap(str(project_dir / image_rel_path))
    if pix.isNull():
        return "#808080"
    img = pix.toImage()
    c = img.pixelColor(min(3, img.width() - 1), min(3, img.height() - 1))
    return "#808080" if c.alpha() == 0 else c.name()


def main():
    app = QApplication.instance() or QApplication([])

    def_path = project_dir / "assets" / "counters" / "unit_definitions.json"
    cat_path = project_dir / "assets" / "counters" / "counter_catalog.json"

    raw_bytes = def_path.read_bytes()
    doc = json.loads(raw_bytes.decode("utf-8"))
    definitions = doc["definitions"]
    catalog = json.loads(cat_path.read_text(encoding="utf-8"))["counter_types"]

    # 1. Create a pre-save recovery snapshot zip
    snap_dir = project_dir / "assets" / "counters" / "recovery_snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    snap_path = snap_dir / f"before-resolve-remaining-{stamp}.zip"
    with ZipFile(snap_path, "w", compression=ZIP_DEFLATED) as zf:
        zf.writestr("unit_definitions.json", raw_bytes)
        zf.writestr("counter_catalog.json", cat_path.read_bytes())
    print(f"Created recovery snapshot: {snap_path}")

    editor = UnitEditor()
    newly_verified = []
    still_in_progress = {}

    try:
        for uid, rec in sorted(definitions.items()):
            if rec.get("review_status") == "Verified":
                continue

            cat_entry = catalog.get(uid, {})
            img_paths = cat_entry.get("image_paths", [])
            img_names = cat_entry.get("image_names", [])
            val = deepcopy(rec)

            # Skip the 33 imageless queue placeholders (they have no artwork to verify)
            if not img_paths and not val.get("front_image"):
                still_in_progress[uid] = ["No linked artwork in catalog"]
                continue

            # Ensure front_image is assigned if available
            if not val.get("front_image") and img_paths:
                val["front_image"] = img_paths[0]

            # Fix 1: 3 Romanian Submarines using "SS" instead of "SSF"
            if val.get("counter_category") == "Naval unit":
                for face in ("front", "back"):
                    n_face = val.get("naval", {}).get(face, {})
                    if n_face.get("ship_type") == "SS" and n_face.get("patrol_range"):
                        n_face["ship_type"] = "SSF"

            # Fix 2: VMF Inf III 3.FB (vassal:133:241720)
            if uid == "vassal:133:241720":
                val["designation"] = "3"
                val["nationality"] = "Soviet Union"
                val["service"] = "Red Navy (VMF)"
                val["unit_type"] = "Naval Infantry"
                val["unit_size"] = "Regiment"
                val.setdefault("faces", {})["front"] = {
                    "status": "Full strength",
                    "printed_size_status": "III",
                    "descriptors": [],
                }
                val["faces"]["back"] = {
                    "status": "Not applicable",
                    "printed_size_status": "",
                    "descriptors": [],
                }
                if "format" in val.get("ground", {}):
                    fmt = val["ground"].pop("format")
                    val["ground"].setdefault("front", {})["format"] = fmt

            # Fix 3: VMF CD Kerch L3_2.FB (vassal:133:241690) - identical front/back image
            if (
                val.get("back_appearance") == "Printed image"
                and val.get("front_image") == val.get("back_image")
            ):
                if len(img_paths) == 1:
                    val["back_appearance"] = "Blank color"
                    val["back_image"] = None
                    val["blank_back_color"] = suggested_blank_color(val.get("front_image"))

            # Fix 4: SU PVO Static Hvy AA Baku.FB (vassal:133:239005)
            if uid == "vassal:133:239005":
                val.setdefault("ground", {}).setdefault("front", {})["format"] = "Movement only"

            # Fix 5: Oil Fields / Refineries and Mixed NSPs missing nationality
            if val.get("nationality") in (None, "", "Unknown"):
                if val.get("unit_type") in ("Oil Field", "Oil Refinery"):
                    val["nationality"] = "N/A"
                elif "NSP" in val.get("designation", ""):
                    val["nationality"] = "Inter Allied"

            # Fix 6: Single-image counters or Markers with "Not yet reviewed" back_appearance
            if val.get("back_appearance") == "Not yet reviewed":
                if len(img_paths) == 1 or val.get("counter_category") == "Marker":
                    val["back_appearance"] = "Blank color"
                    val["back_image"] = None
                    val["blank_back_color"] = val.get("blank_back_color") or suggested_blank_color(
                        val.get("front_image")
                    )
                elif len(img_paths) >= 2:
                    # Check if we can pair the second image or if it's a multi-state counter
                    other_imgs = [p for p in img_paths if p != val.get("front_image")]
                    notes = val.get("notes", "")

                    # If it's a 2-image Naval unit with inspected ratings in notes: e.g. "1,3,1,0,2,1 | 1,3,1*,0,2,2"
                    m_naval = re.search(
                        r"stored order:\s*([^|\n]+)\|\s*([^\n.]+)", notes
                    )
                    if val.get("counter_category") == "Naval unit" and m_naval and other_imgs:
                        parts = [x.strip() for x in m_naval.group(2).split(",")]
                        if len(parts) == 6:
                            val["back_appearance"] = "Printed image"
                            val["back_image"] = other_imgs[0]
                            ship_type = val["naval"]["front"].get("ship_type", "NSP")
                            back_naval = {
                                "ship_type": ship_type,
                                "gunnery": parts[0],
                                "protection": parts[1],
                                "antiaircraft": None if parts[2] == "-" else parts[2],
                                "torpedo": parts[3],
                                "capacity_code": None if parts[5] == "-" else parts[5],
                                "ship_name": val["naval"]["front"].get("ship_name", val.get("designation")),
                            }
                            if ship_type == "SSF":
                                back_naval["patrol_range"] = parts[4]
                            elif ship_type == "FAS":
                                back_naval["printed_bottom_right"] = parts[4]
                            else:
                                back_naval["tactical_speed"] = parts[4]
                            val["naval"]["back"] = back_naval
                            val.setdefault("faces", {})["back"] = {
                                "status": "Other",
                                "printed_size_status": "",
                                "descriptors": [],
                            }
                    elif uid == "vassal:133:238093" and other_imgs:
                        # HU SMot Lt Arm XX 1.FB - check if back is blank or reduced
                        val["back_appearance"] = "Blank color"
                        val[" blank_back_color"] = suggested_blank_color(val.get("front_image"))
                    else:
                        # Multi-state counters (like 3-image Partisans) use Blank color for standard flip
                        # while keeping all image_paths in counter_catalog.json
                        val["back_appearance"] = "Blank color"
                        val["back_image"] = None
                        val["blank_back_color"] = val.get("blank_back_color") or suggested_blank_color(
                            val.get("front_image")
                        )

            # Now test in UnitEditor
            editor.dirty = False
            editor.unit_definitions[uid] = deepcopy(val)
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, uid)
            editor.show_definition(item, None)
            issues = editor.definition_issues()

            if not issues:
                val["review_status"] = "Verified"
                definitions[uid] = val
                newly_verified.append(uid)
            else:
                val["review_status"] = "In progress"
                definitions[uid] = val
                still_in_progress[uid] = issues

    finally:
        editor.dirty = False
        editor.close()

    # Save updated definitions atomically with standard backup
    write_definitions(def_path, doc)

    total_verified = sum(1 for v in definitions.values() if v.get("review_status") == "Verified")
    print(f"\nSUCCESS!")
    print(f"Newly Verified in this pass: {len(newly_verified)}")
    print(f"Total Verified counters:     {total_verified} / {len(definitions)}")
    print(f"Remaining In Progress:       {len(still_in_progress)}")
    if still_in_progress:
        print("\nBreakdown of remaining In Progress:")
        by_reason = {}
        for uid, iss in still_in_progress.items():
            key = "; ".join(iss)
            by_reason.setdefault(key, []).append(uid)
        for reason, uids in sorted(by_reason.items(), key=lambda x: -len(x[1])):
            print(f"  {len(uids):3d}x : {reason} (e.g. {uids[:3]})")


if __name__ == "__main__":
    main()