# Frozen two-stage validation — Map 8

## Save-flow fix

The old Save details action could not save a previously unanswered hex, and Next discarded unsaved details. This is fixed. Close older review windows and relaunch the tool to load the corrected code:

```powershell
.venv/Scripts/python.exe -m audit_tools.terrain_labeler --batch audits/20261112/terrain_pipeline_map8 --unanswered-only
```

Choose a specific terrain, click Add, then **Save answer / details**. A new single detail Clear/Steppe/Swamp uses that broad label; other single details use Other; multiple details use Mixed. Existing broad labels are retained. This mapping uses your explicit text selection, not model inference. All specific details remain stored verbatim as a list. Broad answer buttons still save and advance.

The footer confirms the saved ID, count and absolute file location. Next saves edited details; close asks before discarding edits. A scrollable form keeps controls reachable. Existing backup and atomic replacement behavior remains, and saves merge other hexes from disk to preserve answers made in a separate window. Same-hex simultaneous editing should still be avoided.

Twelve focused tests passed, including the formerly broken new-answer path, clicking the Save button, navigation saving, reopening, and retaining other saved data. Tests use temporary files; the 28 real saved answers were not modified by the fix or tests.

Open from the project root:

```powershell
.venv/Scripts/python.exe -m audit_tools.terrain_labeler --batch audits/20261112/terrain_pipeline_map8
```

There are 36 new hexes. Predictions are hidden. Classify only the magenta-outlined target, using the surrounding map and UICFB p4 key as aids. Roads, railways and place names do not need annotation.

- Use Clear, Steppe or Swamp when one describes the target texture.
- Use Other for terrain outside those classes. Where you can identify it, choose a specific terrain from the dropdown (including Salt Marsh), click Add, then click Other to save everything and advance.
- Use Mixed for combinations; multiple details can be added. Use Unsure where the artwork is unclear.
- Background/desert is separate and may stay Unknown. Select a background before the broad-answer button to save it with that answer.
- The details field can be edited directly as comma-separated names. Notes are optional. On a revisit, Save details without advancing retains the broad answer; Next moves on.

Answers save automatically to this folder's human_labels.json with a backup. All earlier batches and live terrain are untouched. No need to view frozen_predictions.json or protocol internals before labeling; doing so could bias the independent answers.

## Frozen experiment

Map 8 appears in neither model's training keys nor earlier human label files. Both fitted stages, feature/inference source copies and predictions are frozen and fingerprinted in protocol.json before new answers. The rejection decision and optional terrain suggestion are recorded separately from the queue. Parameters and generated images stay local under existing ignore rules.

The eligible candidate pool has 332 native crops from calibrated, playable region interiors (400-pixel board-edge margin), excluding nearly unprinted blank panels. It uses a deterministic spatial grid, shuffled with seed 2026111208, and removes overlapping-region center duplicates. All 36 selected centers are at least 450 source pixels apart.

The first 24 are selected from that eligible pool without consulting model scores or classes. Twelve more probe predicted outcomes, with random fallback if a stratum lacks candidates. Their groups are shuffled together in the UI. These subsets must be scored **separately**: even the random subset is a spatially thinned sample of the eligible grid, not a simple random sample of every map hex or every terrain type. Actual class balance is unknown until human labeling.

Evaluate the existing frozen predictions before any retraining or tuning. Other should receive no terrain suggestion; false accepts count as errors rather than disappearing from the denominator. Mixed and Unsure are reported separately. Salt Marsh remains outside Swamp. No accuracy threshold or deployment approval is presumed in advance, and small per-class counts may leave conclusions unresolved.

## Checks and reproduction

Six native target/context overlays were visually inspected. All 36 keys and image paths are valid, the labeler initializes offscreen, all frozen hashes match, and prior answer/live-terrain hashes remain unchanged. Ten existing focused tests passed; the scoring test additionally checks rejected Other cases, retained/rejected targets, ambiguity counts and refusal to score altered predictions. User acceptance testing of this batch remains pending.

```powershell
# Preparation refuses to overwrite an existing queue.
.venv/Scripts/python.exe -m audit_tools.pipeline_validation_batch prepare
# After all answers are saved: no refit, just score the frozen predictions.
.venv/Scripts/python.exe -m audit_tools.pipeline_validation_batch score
```

Scoring writes frozen_results.json here, separately from all answers and live map data. Full per-example predictions, target rejections, correct target suggestions, Other rejections and ambiguous counts are retained.
