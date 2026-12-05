# Campaign Wargame

Native Python/PySide6 companion. Run commands from the project root using the project's virtual environment.

## Set up on another Windows computer

1. Install Git and Python. Python 3.13 was tested on the desktop described in the source-artwork guide.
2. Clone the project.

   ```powershell
   git clone https://github.com/At11243/boardgamework.git
   cd boardgamework
   ```

3. Restore the private files using the [source artwork guide](docs/source-artwork.md). Transfer the working counter catalog with its image folder, the eight board images, and the reference PDFs you need. Keep the cloned terrain, transport and unit-definition JSON.
4. Create a virtual environment and install the dependencies.

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

Close the app and editor before updating the working files. If your active folder was copied from an archive, confirm it has Git metadata before running `git pull --ff-only`. A pull inside a separate checkout updates that checkout. Use the real clone as the project root on a fresh setup.

## Compatibility and source material

Campaign Wargame keeps the existing save and data format identifiers, scenario and counter IDs, and private asset paths. Open an existing campaign JSON with **File → Open Campaign Save**. The historic names in citations, scenario-specific records, and archived evidence identify the original materials. The existing GitHub repository remains the project repository.

Before any public distribution, review permissions for the original board and counter artwork, rulebooks, charts, orders of battle, and VASSAL files. The tracked source also includes publisher-derived map geometry, transcribed chart and counter values, scenario placements, and extracts or quotations in audit evidence. Review the source and applicable terms for externally sourced geographic data and the derived classifier artifacts in the archived audits. See the [reference inventory](REFERENCE_SOURCES.md) and [source artwork guide](docs/source-artwork.md).

## Run the app

```powershell
# Main application
.\.venv\Scripts\python.exe main.py

# Separate unit catalog editor
.\.venv\Scripts\python.exe -m counters.unit_editor
# Or run counters/unit_editor.py directly with your IDE's Run File button.

# All local tests (temporary fixtures, no real saved data)
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

## Code layout

```text
main.py                 Application entry point, docks and menus
maps/                   Map view, terrain editor, geometry, grids and mapping helpers
counters/               Counter browser/editor, instance state, face rendering, stack inspector
game/                   Campaign setup, turn and logistics panels, combat dialogs, and action history
rules/                  Turn, weather, movement, logistics, combat, and rules data
tests/                  Automated tests
assets/                 Local board and counter images, local catalog, and versioned unit definitions
reference/              Private rulebooks, charts, and orders of battle
```

Terrain and transport JSON live in the project root. The unit editor stores reviewed definitions in `assets/counters/unit_definitions.json`, with separate files for the imported catalog and local backups. The active rules code uses the `rules/` package. The standalone unit editor supports direct-file and module launching.

### Starting borders

Open the campaign and choose **Borders → Border Editor**. Select a nation and drag **Paint starting nationality** across playable hexes. Release to save the stroke. To fill an area, paint a closed ring of assigned hexes, choose **Fill blank territory**, and click a blank hex inside. The fill includes all blank hexes in the ring, including unreviewed terrain and water, so check the preview before confirming. Paint, single-hex assignment, and this fill can all be used before terrain review. Use the brush to clear nationality from any entirely water hexes that were included.

Use **Printed border tools** to trace source markings separately. Select the **Printed border type** and turn on **Show Printed Borders** as needed. The thick charcoal international border and the dark-blue sea/air-zone line are separate symbols in [UICFB, p4](reference/charts/UICFB.pdf).

Prioritize the active international borders and starting land assignments for June II 1941. The general rules describe the printed baseline as September 1939 and use scenario or Political and Economic rules for dated changes (R16a 2.F.1, printed p9 / PDF p11). Internal and future lines can be recorded when a scenario uses them. The editor uses International Border marks for fill boundaries.

Assign the starting nation to land-bearing hexes, including a confirmed small island or peninsula. The one-quarter rule classifies Limited Land Mass for stacking (R16a 5.A.8.a, printed p26 / PDF p28).

**Fill within marked borders** uses the drawn international hexsides and verified water. **Allow coastline-only fills** lets water enclose an island without a marked political border. Use **Fill printed enclave** when an existing closed international outline crosses water, such as Hanko. It checks the entire outline, then offers to assign the verified land-bearing hexes. The confirmation names skipped hexes with unresolved terrain. Run the fill again after reviewing them. If a fill stops at an unresolved edge, the panel names the location and can center the highlight. Select **Clear starting nationality** to erase assignments with the brush, single-hex tool, or one of the printed-border tools. **Esc** exits the active tool and **Undo last map edit** reverses the most recent saved mapping action.

Choose **Flag for review** and click a suspicious hex to add an optional note. Flags can be applied to any playable hex, including a verified one, and are stored separately in `map_review_flags.json`. The map review list can center a flagged hex or clear its flag once it has been checked. **Show flagged hexes** highlights the outstanding items.

For interactive testing, use **File → Open 1941 Eastern Front Campaign** to open the eight boards and start the guided June II setup, or **File → Open Kerch Turn Walkthrough** for a smaller practice turn. In the unit editor, open a Verified counter and check its assigned appearances.

See the [project context](PROJECT_CONTEXT.md) for the latest checkpoint, the [rules checklist](RULES_IMPLEMENTATION_CHECKLIST.md) for implemented and manual rules, and the [map review handoff](AI/verification-plan.md#resume-on-another-computer) for resuming verification.

Game > Players and Nations configures local teams (Axis × Allied), names and whole-nation assignments. Suggest Balanced Split counts placed instances with Verified nationality metadata; hover over the report for unknown/unreviewed IDs. The chart-derived roster is editable, including Neutral and added nations. Save the setup dialog, then save the campaign to persist it. Online/PBEM choices and AI mode configure assignments only; multiplayer transport, AI opponents, and control permissions are future work.


## Artwork-reviewed counter batches

The user has authorized assistant verification of clear entries. `counters.batch_review` automates validation, review status and safe addition of visually reviewed proposals. It does not perform unattended OCR or infer ratings from filenames. Existing manual and completed definitions remain protected; only unchanged, explicitly fingerprinted inventory placeholders may be promoted.

```powershell
# Preview the original pilot. Existing IDs are skipped.
.\.venv\Scripts\python.exe -m counters.batch_review counter_batches/german_infantry_01.json
```

Use `--apply` with a newly reviewed proposal after checking its preview. The batch tool saves atomically and keeps timestamped backups.

Each proposal records identity/front/back review evidence and artwork SHA-256 fingerprints. New entries become Verified only when these reviews are complete, all assigned artwork is fingerprinted and linked to that catalog entry, no issues remain, and the real editor's completeness checks pass. Other new entries stay In progress with reasons in notes and `batch_review` metadata. Changed artwork aborts the batch; concurrent definition changes abort the write. This verifies counter metadata, not gameplay legality.

The October batches document how the review grew from infantry pilots to the full catalog. For the latest saved totals, artwork availability, and remaining questions, see the [counter review status](COUNTER_REVIEW_STATUS.md). Earlier aircraft and physical-sheet reviews are in the [counter review archive](docs/archive/counter-reviews/).

## Counter movement

**File → Open Kerch Movement Demo** loads a three-counter practice setup in the Ground Movement phase. Select **Move Counter**, click QE:1023 and then Proyozerne (QE:1123), and press **F8**. The route starts at Lenine (QE:0923). Open the demo again to reset it. Hex Stack shows the movement points and the starting ownership. Use **View → Hex Information** to reopen the map editor.

In Movement Phase, selecting a movable counter shows its reachable hexes. Choose a movement mode, click **Move Counter**, then click any highlighted destination; the counter follows the cheapest affordable route. You can use remaining points with another destination click. **Done Move** or **F8** confirms the whole route; **Escape** cancels it. Undo/Redo applies to the completed move.

Each reachable hex has a faint inset fill and outline, with a total count in Hex Stack. Green marks calculated reachable hexes. Dotted green identifies the one-hex minimum-movement exception, which spends all remaining MPs. Yellow indicates missing or unreviewed movement information; clicking it explains what needs completing, and automatic routing does not continue through it. Red marks prohibited hexes along the reachable boundary; clicking red explains the unit-type or terrain restriction without moving the counter. Hex Stack displays movement feedback and rejection reasons. The range reflects implemented checks rather than a guarantee of complete rules legality.
