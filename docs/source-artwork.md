# Source artwork and private project files

The campaign and unit editor resolve artwork relative to the working project folder. Keep the original filenames and relative paths when transferring a working installation. Git supplies the campaign geometry, terrain and transport JSON, reviewed unit definitions, and selected review evidence.

| Local path | What to restore |
| --- | --- |
| `assets/maps/` | The eight original Barbarossa board PNGs listed below. The installed files match the map images in `Maps - Barbarossa v1.7h.vmdx` byte for byte. |
| `assets/counters/counter_catalog.json` | The working catalog imported from `Counters - Barbarossa v1.7g.vmdx`. It supplies the `vassal:133:…` IDs used by the reviewed definitions and older campaign saves. |
| `assets/counters/images/` | The extracted counter PNGs from the working installation, including any faces recovered from other editions. The saved paths use hashed filenames. The filename hash identifies an archive member name, so two files with the same name can still contain different artwork. |
| `assets/counters/airbase_marker.png` | The original `images/Airbase.Mrk.png` from the TSWW base VASSAL module v1.7g. Its `buildFile.xml` assigns the image to Airbase piece 93413. Guided opening deployment uses this file to place the fixed airfields that host starting aircraft. |
| `reference/` | Private rulebooks, charts, orders of battle, and other evidence. Use the filenames and editions in the [reference inventory](../REFERENCE_SOURCES.md). |
| `assets/generated_map/uic/` | Four optional PNG motifs for the standalone terrain generator: `broadleaf.png`, `conifer.png`, `steppe.png`, and `reeds.png`. See the [terrain generator setup](../AI/terrain-generator.md#standalone-expansion-maps). |

Keep the Git copy of `assets/counters/unit_definitions.json`, `map_terrain.json`, and `map_transport.json` when restoring private assets. Transfer campaign saves and local recovery ZIPs separately as needed.

## Campaign board files

The separate **Game → Strategic Map** review opens the original `FB SZ Map 440 -256.png` from `Maps - MBBHAB v1.7g.vmdx`. Open the extension directly or place the original extracted PNG under `assets/maps/` using that filename. It contains FBSZ1 and FBSZ2 and is separate from the eight tactical campaign boards.

The campaign layout in [maps/campaign_layout.py](../maps/campaign_layout.py) expects these exact names under `assets/maps/`.

```text
Map 02.HAB.png
Map 03.FB.png
Map 05.BHB.png
Map 06.FB.png
Map 08.HFB.png
Map 09.FB.png
Map 11.FBMNMKx.png
Map 12.FBMN.png
```

If restoring only the boards from an archive, extract those eight members from its `images/` directory and place them directly in `assets/maps/`. Their pixel dimensions and printed grid alignments underlie the saved map geometry and review crops.

Northern Iran is part of published Barbarossa, including the Iranian border areas on sheets RE and SE shown in the printed map layout and referenced by the Soviet OB (v1.7 PDF pp26–27). The combined VASSAL board `Map 12.FBMN.png` includes both `FB-RE` and `FB-SE` and the narrow `MN-RD` and `MN-SD` continuation strips along its south edge. Tehran is inside `FB-SE` on the installed board. The installed image matches the Barbarossa v1.7h archive byte for byte. The separate Mare Nostrum & Balkan Fury v1.7g archive uses a different `Map 12.MN.png`. Paint the actual Iranian land as Iran and use the selected module to determine which areas are in play. The OB refers players to Operation Battleaxe for invasion forces missing from Barbarossa. [Publisher's Barbarossa map description](https://www.tkc-games.com/cool_timeline/1941-barbarossa/)

## Counter catalog and supplemental faces

Restore the working catalog and image folder together. If the catalog must be rebuilt, run `.\.venv\Scripts\python.exe -m counters.import_counters` with the original v1.7g counter extension in a separate copy of the project. The importer extracts its selected extension's images and replaces `counter_catalog.json`. Check its IDs against the saved definitions before transferring the output. The local v1.7h Barbarossa extension carries byte-identical copies of all 9,696 images in the working catalog, but its piece IDs differ. Its archive can be used to recover those image bytes while keeping the v1.7g catalog. The v1.73b extension supplied supplemental face artwork.

The combined `setup_vassal_assets.py` helper can overwrite extracted board PNGs and rebuild the local counter catalog for each selected archive with counter slots. Use a fresh setup folder if testing archives or editions.

The following four files still need a private transfer into `assets/counters/images/` on the audited desktop. Copy the files from the working v1.73b-backed installation using these exact names.

| Saved counter ID | Mountain front | Ski alternate |
| --- | --- | --- |
| Monte Cervino (`vassal:133:238354`) | `8b5c0301afb4c581168d.png` | `55db060e3bf07a2be1fc.png` |
| Rotta (`vassal:133:238666`) | `91483f355b0433c4d782.png` | `f9b5455562bb0c6d5c01.png` |

These assignments are retained in `unit_definitions.json`. Both alternates are reviewed full-strength ski faces. The [counter art review](../demo/Counter-Art-Questions.md) documents the source comparison.

## Desktop check

On November 29, 2026, all eight board PNGs and all 9,696 image paths in the v1.7g catalog resolved locally. The four supplemental face paths above were the only missing assigned front or back images in the saved definitions. The supplied TSWW PDF archive restored the UICFB terrain key and ten other Barbarossa references at their canonical paths. All 13 distinct PDFs in the [reference inventory](../REFERENCE_SOURCES.md) now match their recorded hashes. Physical counter-sheet scans and generated terrain motifs were absent from the project folders checked.

After transferring the missing faces, open the [unit editor](../README.md#run-the-app) and inspect both appearances of Monte Cervino and Rotta. For map review, open the campaign and confirm all eight boards load, then use the original board and UICFB PDF page 4 to check the selected hex. [Resume map verification](../AI/verification-plan.md#resume-on-another-computer)
