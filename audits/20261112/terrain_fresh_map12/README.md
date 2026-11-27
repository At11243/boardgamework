# Fresh-board challenge: Map 12, 36 hexes

## Completed answers and optional named details

All 36 answers are saved; see FROZEN_RESULTS.md for the frozen evaluation. The labeler now offers a specific-terrain dropdown including Salt Marsh and an editable comma-separated field for combinations. Pick a detail and click Add, then **Save details without advancing** to retain the existing broad answer. Notes and background uncertainty can also be recorded. Detailed annotations remain separate from the three-class training labels; nothing is automatically reinterpreted or applied to the map.

To optionally revisit only the 26 Other answers (Mixed/Unsure would also be included if present):

```powershell
.venv/Scripts/python.exe -m audit_tools.terrain_labeler --batch audits/20261112/terrain_fresh_map12 --review-other
```

Use Next after saving details. You do not need to repeat the ten Steppe/Swamp answers. Leaving unspecified Other entries alone is valid. Seven focused tests passed, including temporary-data persistence of details, original broad answer, unknown fields and backup contents. The 26-item filter was initialized offscreen without changing real answers.

```powershell
.venv/Scripts/python.exe -m audit_tools.terrain_labeler --batch audits/20261112/terrain_fresh_map12
```

Use the same controls as before. The right image shows surrounding map; **only the magenta-outlined hex is the target**. Choose the visible land texture, with Other/Mixed/Unsure when appropriate. Background defaults to Unknown. If confident about desert, choose Desert or Not desert **before** the terrain button, which saves both answers. Color alone need not resolve the classification. The UICFB p4 button opens the source key. Answers save automatically to this directory's human_labels.json, separately from both earlier batches and the live map.

## Purpose and selection

Map 12 has not supplied human labels to the training or development batches. The existing detector is frozen before these answers: frozen_model.npz, frozen source copies and SHA-256 fingerprints in selection_provenance.json. No tuning or training on this batch should occur before scoring those frozen predictions.

A deterministic spatial candidate grid produced 293 native crops (see provenance for the authoritative count). Candidate groups were selected by the **frozen model's predictions**, not confirmed truth: ten likely Clear, ten likely Steppe and two likely Swamp met the distance constraints; fourteen additional feature-diverse examples bring the batch to 36. The aim was balanced target-class coverage, but the available candidate pool did not provide ten sufficiently separated Swamp candidates. Do not force examples to match these expectations. This board spans unfamiliar palettes and other terrain, intentionally testing distribution shift and how often a three-class detector would be inappropriate.

Selection is shuffled and its groups/predictions are not shown in the labeler. All targets are at least 450 source pixels apart, have centers at least 500 pixels from the board edge, are within their calibrated region and pass existing playability checks. Native crops and context polygons use the application geometry and stable board/region/column/row keys. Printed references are derived from existing calibration; preserve stable keys if a printed number disagrees.

This is a model-stratified challenge, **not a uniform random sample** of whole-board terrain. Results cannot establish whole-board prevalence or general accuracy. Report actual human class counts and out-of-scope failures, including Other/Mixed/Unsure, rather than evaluating only favorable target classes. The detector has no calibrated confidence or trained rejection rule; any forced predictions on other terrain need to be reported explicitly. If this batch later enters training, reserve another untouched board for final evaluation.

## Checks and reproduction

Six context overlays were inspected visually for alignment. All 36 images/contexts and queue keys are validated offscreen; no previous answers or live terrain data were modified. Predictions remain separate from the unanswered queue. Both earlier answer sets are preserved (this queue starts unanswered).

Prepare with `.venv/Scripts/python.exe -m audit_tools.fresh_terrain_batch`. Preparation refuses to overwrite an existing queue. It requires the fitted symbol model and original Map 12 PNG; copied reference key is a local derivative of UICFB p4. Images, copied model parameters and caches remain local under existing ignore rules. Do not rerun preparation just to open the labeler.
