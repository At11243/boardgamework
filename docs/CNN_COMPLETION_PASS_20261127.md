# Remaining 323 hexes and transport CNN experiments — 2026-11-27

The remaining **323** hexes are saved and complete under all three existing review components. The saved canonical playable total is **10,976**, meeting the follow-up goal of 1,000 net additional complete hexes against 9,976. This includes the earlier correction reopening 41 detail approvals: 718 + 323 − 41 = 1,000. Historical snapshots in earlier reports are retained.

| Component | Before this pass | Saved after | Gain |
|---|---:|---:|---:|
| Terrain verified | 14,256 | 14,256 | 0 |
| Map details verified | 10,932 | 11,199 | 267 |
| Transport verified | 14,162 | 14,485 | 323 |
| All three verified | 10,653 | 10,976 | 323 |

Counts use 34,302 unique canonical playable campaign keys, excluding three saved entries outside that set. Every newly complete hex already had a verified terrain component. Only missing detail/transport statuses and their provenance changed. Terrain values, manual features, unknown fields, existing verified components, and all 65 transport connections were preserved. Transport JSON is byte-identical.

## Direct visual verification

Adjudicated 718 native-artwork panels on 15 sheets: 323 confirmations and 395 panels left pending. Another 48-panel sheet was observed but not adjudicated or applied. The confirmed targets are 297 sea hexes and 26 steppe hexes. They are distributed across Map 2 (56), Map 8 (4), Map 9 (48), Map 11 (111), and Map 12 (104). Terrain predictions did not authorize a verification.

Checked the target interior, six sides, corner neighborhoods, printed numbering, routes, sites, water and relief features, and border ink directly. Clipped targets and erased numbering were excluded. Coastal/ferry uncertainty, land in saved Water targets, and unresolved grey/black borders were left pending. The existing 41 conservative border deferrals were not reopened or promoted in this pass.

UICFB **PDF p4**, Terrain Key and Strategic Map Terrain Information, supplies the governing symbol reference. Broad blue sea/air-zone outlines were identified against that key and a wider original-artwork view (`sea-zone-context.png`); they were not entered as political borders or transport links. Existing zone fields were preserved. Printed coordinate/map-title lettering was distinguished from site and route symbols. Grey/black border cases remain separate from these blue outlines.

Evidence under `audits/map_vision_pilot/cnn-positive-20261127/`:

- `steppe-manifest.json`, `water-manifest.json`: frozen saved-file hashes, native panel identities, clipping flags.
- `visual-decisions.json`: explicit panel signoffs, image hashes, reference and review scope.
- `completion-plan.json`: exact before-properties and permitted status/provenance patches for 323 keys; original artwork hashes.
- `verification_report.json`, `final-integrity.json`: saved counts and preservation checks.
- `map_batches/campaign-review-20261127-completion.json`: durable batch summary outside the audit directory.

Recovery archive: `mapping_backups/before-native-completion-20261127.zip`. It contains the exact pre-save terrain and transport bytes. Save used the existing atomic replacement and backup helper. Saved terrain SHA-256: `a3db5209c1aabad04953b5ad3c584b3f0ddc9d93697a25e22f080ee2520ddd7d`; unchanged transport SHA-256: `d590cf639e8db06ec47e165cd4b6932de62db9ec08853322a380e519ed964b9c`.

## CNN work and measured limits

Expanded the retained component-specific corpus with **93 crossing-positive and 10 empty training examples**, plus 16 calibration positives and 124 positives/45 empty evaluation examples. Labels came from earlier visual rail, ferry, coastal-vertex and alignment reviews, with no physical-edge label conflicts. Maps 2/3/5/6/12 remain training, Map 9 calibration, and Maps 8/11 evaluation. Shared opposite edges and cross-split reflection-equivalent pixels are checked before fitting. New guards reject incorrect board-role assignments, duplicated physical edges, and unsupported labels.

The common development evaluation has **683 edges: 260 Crossing and 423 No crossing**. Calibration has 256 edges. These are curated, repeatedly used development boards, not a newly independent test. Scope is crossing presence only; no transport subtype, terrain, or whole-hex accuracy is implied. Thresholds were chosen from Map 9, and wider-model selection used calibration macro recall before evaluation.

| Experiment | Raw correct / 683 | Crossings found / 260 | Missed crossings | Correct / wrong empty calls above calibration cutoff |
|---|---:|---:|---:|---:|
| Retained 8-filter reference | 591 | 231 | 29 | 276 / 14 |
| Additional positives, same architecture | 526 | 214 | 46 | 57 / 0 |
| 16 filters, smaller training step | 526 | 209 | 51 | 69 / 1 |
| 32 filters, smaller training step | 497 | 199 | 61 | 0 / 0; no cutoff |
| 8 filters, four-direction augmentation and averaging | 581 | 230 | 30 | 73 / 1 |

The reference weights are array-identical to the previously retained `cnn-resumed-20261127/expanded.npz`. The enlarged evaluation exposes more failures than its older 514-edge evaluation; older metrics must not be substituted for this scope. Directly inspected all 29 reference misses in native context and aligned strips (`missed-crossings.png/json`): dashed ferries and sparse near-corner route strokes are important failure modes. Those evaluation cases were used for error analysis only, not training.

**No new checkpoint was promoted.** The new fits underperformed the reference on calibration and raw development correctness. The four-direction experiment adds direction invariance, but does not justify replacing the reference. All frozen checkpoints and per-example predictions remain available. `model_registry.json` records the retained suggestion-only model and rejected experiments. Automatic neural verification stays disabled; reviewer defaults are unchanged.

The newly approved hexes supply **1,938 empty-edge observations**, not 1,938 independent physical edges. After geometric deduplication with the enlarged positive corpus, `future-merged-labels.json` contains **6,420** unique physical edges with board roles retained and zero label conflicts. The current CNN comparisons did not use this new export. Future training should retain class/context caps and address sparse crossing geometry, rather than letting additional easy sea negatives dominate.

## Validation and manual checks

**63 focused tests passed**, covering synthetic temporary persistence/backup, source provenance, changed images, clipping, duplicate approvals, split guards, review statuses, checkpoint loading and CNN behavior. No persistence test wrote real map definitions. An initial new test fixture needed its changed decision file written before the intended mismatch assertion; corrected and rerun successfully.

Independent post-save checks reconstructed the entire saved JSON from the exact backup plus the 323 allowed patches; compared canonical counts; checked image hashes, transport bytes and ZIP integrity; validated frozen/future label splits; and loaded all five new checkpoints with finite weights and no evaluation-board training overlap. No source artwork or reference PDFs were changed. No commit or push.

Live GUI interaction remains untested. Suggested manual checks:

1. Launch `.venv/Scripts/python.exe main.py`; inspect Map 11 FB-PE:2621 (internal key 1,77). Lake/Sea should retain its terrain and show detail and transport Verified.
2. Inspect Map 9 FB-RF:0027 (internal key 23,12). Steppe should remain unchanged, with details and transport Verified.
3. Open a key listed as deferred in `visual-decisions.json` or the earlier border audit. Its pending component should remain pending; existing feature and zone fields should remain as entered.
4. Inspect transport connections and verify the existing 65 links remain present. Keep uncertain crossings and borders in the normal manual review workflow.
