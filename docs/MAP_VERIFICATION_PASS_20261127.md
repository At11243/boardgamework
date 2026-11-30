# Resumed map verification pass — November 27, 2026

**Correction during the subsequent CNN pass:** 41 recent detail approvals were
reopened after checking printed borders against UICFB Terrain Key PDF p4.
The initial snapshot below is historical: the corrected saved total is **9,935**,
the corrected complete-hex gain is **974**, and details total **10,229**.
Terrain and transport totals are unchanged. See
`audits/map_vision_pilot/cnn-resumed-20261127/prior-review-border-audit.json`
for the exact affected records, visual recheck, and restoration patches.
Thick grey/black border outlines must not be treated as empty grid overprint.

The interrupted verification pass resumed from a baseline of **8,961** complete
hexes. **1,015** additional hexes are now complete, giving **9,976** across the
**34,302 unique playable campaign hexes**, counted using canonical keys and the
current campaign grid definitions. Three saved records outside that playable
set are excluded from these totals.

| Component | Before | Saved after | Gain |
|---|---:|---:|---:|
| Terrain | 14,256 | 14,256 | 0 |
| Map details | 9,908 | 10,270 | 362 |
| Transport | 12,561 | 13,444 | 883 |
| All three complete | 8,961 | 9,976 | 1,015 |

The gain comprises 653 hexes missing transport only, 132 missing details only,
and 230 missing both details and transport. Board gains: Map 2 +200, Map 3 +162,
Map 5 +451, Map 6 +132, Map 8 +48, Map 9 +15, Map 11 +6, Map 12 +1.
This is campaign-wide progress; it does not certify every Kerch route or supply
condition. Neither the walkthrough nor the separate Crimean supply fixture changed.

## Evidence and review decisions

Every approval refers to an individually inspected panel in a native-scale
artwork contact sheet, with surrounding edge context. Source PNG hashes and
canonical keys are in the frozen manifest. The pass inspected 1,534 panels:
1,015 accepted and 519 deferred. `woods-Map11-01` was prepared but not reviewed.
The target hex must lie entirely within its source image. Some outer context
margins are clipped even though the full target and its printed sides remain
visible; those are distinguished from clipped target hexes. Nine initially
considered Map 2 target hexes failed the latter check and were excluded.

Direct visual review, not classifier confidence, authorized each saved status.
The greater-than-95% threshold is review judgment, not a statistically calibrated
model result. Auxiliary native-detector flags supplied additional review prompts;
approved flagged strokes were woodland symbols, grid/superhex overprint, or
lettering. Enlarged comparisons and recorded resolutions accompany the audit.
No checkpoint performance metric or new gameplay rule is claimed by this pass.

Unclear routes, rivers, settlement/port features, and incomplete printed grid
coverage remain deferred. Existing positive hexside records were not erased or
blanket-approved. Existing terrain components were retained; no terrain values
were generated or reclassified.

Three deferred Map 8 records have saved Water/Lake-Sea data but land and transport
in their source crops. Their existing data was preserved for a separate review:

- `Map 8 / FB-OE / 52,43` — panel 1 of `water-Map8-01` (printed 2248).
- `Map 8 / FB-PF / 34,55` — panel 2 of that sheet (printed 0416).
- `Map 8 / FB-PF / 37,52` — panel 3 of that sheet (printed 0113).

The original five Map 8 detail candidates were revisited. Only
`Map 8 / FB-QF / 21,90` (printed 0930) was completed; the other four retain
unresolved river/coast/port review work.

## Files and recovery

- Batch: `map_batches/campaign-review-20261127-resumed.json`.
- Evidence: `audits/map_vision_pilot/verification-20261127/manifest.json`,
  contact-sheet PNGs, `decisions.json`, and `review_log.json`.
- Exact before/patch records: `plan.json` in the evidence directory.
- Saved totals and validation: `report.json` and `integrity.json` there.
- Pre-save ZIP: `mapping_backups/before-verification-20261127-resumed.zip`,
  containing exact original `map_terrain.json` and `map_transport.json` bytes.

Only `map_terrain.json` review statuses and provenance changed. The entire saved
document was compared against the original plus the explicit approved patches.
Existing terrain, surface, hexsides, settlements, ports, weather, row metadata,
top-level metadata and unknown fields were preserved. `map_transport.json` is
byte-identical to the pre-save copy. Original artwork and reference PDFs were
not modified. The save used the existing atomic replacement and ZIP backup helper.
The apply script refuses stale source/map fingerprints, duplicate approvals,
manual In progress transport records, existing transport links, positive stored
features requiring separate review, and clipped target artwork. Reapplying this
completed pass against the changed map is intentionally refused.

## Verification and manual checks

Twenty focused tests passed: four pass-specific temporary-fixture tests, ten
campaign-review tests, one water-transport persistence test, and five map-review
status/Qt tests. Tests of persistence used synthetic temporary files. The sandbox
blocked its Windows temporary directory initially; the same tests passed with
approved access. Post-save backup integrity, exact original bytes, unchanged
transport, intended-patch-only document equality and canonical counts all passed.

Live interactive GUI validation has not been performed. To check manually:

1. Restart or reload the map-review app before saving from an already-open editor.
2. Inspect Map 8 / FB-QF printed 0930 (internal 21,90): terrain, details and
   transport should all show Verified, with the original Steppe/weather data.
3. Inspect Map 5 / BK-TI printed 0132 (internal 13,7): transport should now be
   Verified and the existing water terrain retained.
4. Inspect the three deferred Map 8 discrepancy records above: transport must
   remain pending and existing terrain must not have been silently replaced.
5. Recount with the current playable-cell set: 9,976 complete, 14,256 terrain,
   10,270 details and 13,444 transport Verified.

For the next pass, prioritize feature transcription in the deferred queue and
the three Map 8 discrepancies. Preparing a contact sheet alone does not verify
its contents. Continue to preserve manual records and evaluate full completion
separately from the three component totals. No commit, push or publication occurred.
