from pathlib import Path
from zipfile import ZipFile
from counters.import_counters import extract_counters
from maps.campaign_layout import barbarossa_boards
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox


def main():
    app = QApplication([])
    project_dir = Path(__file__).resolve().parent
    maps_dir = project_dir / "assets" / "maps"
    maps_dir.mkdir(parents=True, exist_ok=True)

    expected_maps = {filename for _, filename, *_ in barbarossa_boards}

    filenames, _ = QFileDialog.getOpenFileNames(
        None,
        "Select your Barbarossa .vmod and/or .vmdx files",
        str(Path.home() / "Downloads"),
        "VASSAL files (*.vmod *.vmdx *.zip);;All files (*.*)",
    )

    if not filenames:
        print("No files selected.")
        return

    extracted_maps = []
    counter_results = []

    for filepath in filenames:
        path = Path(filepath)
        print(f"Scanning {path.name}...")

        with ZipFile(path, "r") as archive:
            names = archive.namelist()

            # 1. Check for any of the 8 campaign map boards
            for member in names:
                basename = Path(member).name
                if basename in expected_maps:
                    dest = maps_dir / basename
                    print(f"  -> Extracting map: {basename} to assets/maps/")
                    dest.write_bytes(archive.read(member))
                    extracted_maps.append(basename)

            # 2. Check if this file contains PieceSlots (counters)
            if "buildFile.xml" in names or "buildFile" in names:
                xml_name = (
                    "buildFile.xml" if "buildFile.xml" in names else "buildFile"
                )
                xml_text = archive.read(xml_name).decode(
                    "utf-8", errors="ignore"
                )
                if ".PieceSlot" in xml_text and "buildFile.xml" in names:
                    print(f"  -> Extracting counters from {path.name}...")
                    _, catalog = extract_counters(path, project_dir)
                    counter_results.append(
                        f"{path.name}: {len(catalog['images'])} images, "
                        f"{len(catalog['counter_types'])} counter definitions"
                    )

    missing_maps = sorted(expected_maps - set(extracted_maps))
    existing_maps = [m for m in expected_maps if (maps_dir / m).is_file()]

    summary = (
        f"Maps extracted this run: {len(extracted_maps)}\n"
        f"Total maps ready in assets/maps/: {len(existing_maps)} / 8\n"
        + (
            f"Still missing maps: {', '.join(missing_maps)}\n\n"
            if missing_maps
            else "All 8 maps ready!\n\n"
        )
        + (
            "Counters extracted:\n" + "\n".join(counter_results)
            if counter_results
            else "No counter PieceSlots found in selected file(s) (if counters are in a separate .vmdx extension, run again and select that .vmdx)."
        )
    )
    print("\n" + summary)
    QMessageBox.information(None, "VASSAL Asset Extraction Complete", summary)


if __name__ == "__main__":
    main()