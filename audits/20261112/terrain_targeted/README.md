# Targeted terrain batch — 36 new hexes

Run from the project root:

```powershell
.venv/Scripts/python.exe -m audit_tools.terrain_labeler --batch audits/20261112/terrain_targeted
```

The left image shows the target crop at 3× native pixels without smoothing. The right image shows its surroundings; the magenta polygon outlines the target. Use the UICFB p4 button to compare actual reference symbols and background swatches.

Choose Clear, Steppe, Swamp, Other, Mixed or Unsure for the visible target terrain. Background is separate: it defaults to Unknown. Optionally select Desert or Not desert **before** clicking the terrain answer. The terrain button saves both answers. Do not guess a background classification from geography. A blue weather-zone overlay is not a base terrain color.

Answers are saved automatically in this directory's human_labels.json, with a backup of the previous save. The original 72 answers remain in audits/20261109/terrain/human_labels.json. No live map data is changed. Previous/Next revisits examples; saved answers and background choice are displayed when revisiting.

## Selection and limits

There are 18 new Map 6 training candidates and 18 new Map 9 evaluation candidates. Color/texture similarity retrieved six candidates near each of the three target texture groups per board, using **training** examples only. Retrieval targets are deliberately not shown as answers; this is not automatic verification. The selected candidates may be wrong, mixed or out of scope. Some contain similar small grass symbols, which is useful for resolving the original model's confusion. All 36 keys are unique and absent from the original queue. Within-board choices have centers at least 190 source pixels apart.

Map 9 stays excluded from training. Because its earlier evaluation has already been observed and these candidates are deliberately selected, this is a targeted diagnostic evaluation, not an unbiased random estimate of whole-map accuracy. A fresh untouched board will be needed for a final evaluation after model changes. Background/desert answers will not automatically become Clear/Steppe/Swamp training labels. No new model is trained from unanswered candidates.

Six target/context overlays were visually inspected for alignment. All 36 crop/context paths and both image widgets were checked offscreen. Three existing terrain-tool tests passed. Original answers were checked byte-for-byte unchanged; the test wrote no new human answers. Interactive usability still needs user testing.

Preparation is reproducible with `python -m audit_tools.targeted_terrain_batch` using the project's .venv interpreter and the earlier export/features. It refuses to overwrite an existing queue. The reference image is a local derivative of UICFB PDF p4; original charts and board art are unchanged. Generated images remain local under the existing ignore rules.
