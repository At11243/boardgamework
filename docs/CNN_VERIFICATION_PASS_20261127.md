# CNN training and verification pass — November 27, 2026

## Saved result and working target

**718 additional map hexes are fully reviewed.** The current saved total is
**10,653** of **34,302 unique playable campaign hexes**. All counts use canonical
keys and the same campaign-cell set as the preceding pass; three saved records
outside that set are excluded.

| Component | Corrected starting count | Saved count | New gain |
|---|---:|---:|---:|
| Terrain | 14,256 | 14,256 | 0 |
| Map details | 10,229 | 10,932 | 703 |
| Transport | 13,444 | 14,162 | 718 |
| All three complete | 9,935 | 10,653 | 718 |

The pass started with an initially reported 9,976 complete hexes. Checking the
terrain key exposed uncertain/missed border details in 41 preceding approvals;
those detail reviews were reopened first. Consequently this pass's **net gain
against 9,976 is 677**, and the **1,000 net-gain target remains 323 hexes away**.
The target has not been met. Do not turn a numerical target into permission to
promote doubtful classifier output.

Every newly saved status has direct visual signoff. The CNNs screened candidates;
none of these 718 hexes was marked Verified from a neural prediction alone.
Terrain was already verified for this accepted set and was preserved. Board gains:
Map 3 +105, Map 6 +4, Map 8 +19, Map 9 +493, Map 11 +1, Map 12 +96.

## Training data and leakage guards

The preceding pass supplied **5,298 explicit no-crossing edge observations from
883 visually reviewed hexes**. Details-only approvals did not become transport
labels. Likewise a newly complete hex did not silently become a new terrain
transcription. Terrain training distinguishes inherited verified component values
from newly reviewed detail/transport context; see `terrain/label_provenance.json`.

Transport sources were normalized to Crossing / No crossing. Opposite observations
of the same physical edge were deduplicated using native geometry, conflicting
truth was quarantined rather than overwritten, and reflection-equivalent identical
pixel crops spanning split roles were excluded. No conflicts were found in these
exports. Reviewed additions were sampled by board and context rather than letting
thousands of water negatives dominate every update.

Training boards are Maps 2, 3, 5, 6 and 12; Map 9 selects exploratory acceptance
margins; Maps 8 and 11 are held out from fitting. Augmentation happens after the
split. These are **curated, repeatedly inspected development boards**, not a fresh
blind estimate of campaign-wide accuracy. Shared-edge/pixel deduplication does not
make neighboring artwork statistically independent.

## Matched comparisons

### Terrain CNN

The palette CNN retains its eight existing outputs: Clear, Steppe, Woods, Hills,
Mountain, Desert, Sandy Desert and Other. Other includes combinations such as
Woods + Lakes; this pass does not claim a trained combined-terrain output.

Both fits used the same 296 evaluation hexes on Maps 8 and 11, the same calibration
split, 15 epochs, reflection augmentation and architecture. The baseline had 803
training hexes; expanded training had 1,073.

| Result on the same evaluation set | Baseline | Expanded |
|---|---:|---:|
| Raw correct predictions | 239 / 296 | 253 / 296 |
| Correct calls above calibration cutoffs | 140 | 147 |
| Wrong calls above cutoffs | 2 | 0 |
| Deferred | 154 | 149 |

Expanded accepted outcomes by true class: Woods 111 correct / 0 wrong / 5 deferred;
Hills 21 / 0 / 0; Mountain 15 / 0 / 0. Clear (55), Steppe (27) and Other (62) were
all deferred at the configured acceptance cutoffs. This evaluation contains no
Desert or Sandy Desert examples; their calibration cutoffs are not a held-out
performance claim. Zero observed errors among 147 accepted examples is not a
guarantee for unseen artwork or other classes.

Candidate checkpoint: `terrain/expanded/palette.npz` under the experiment folder.

### Crossing CNN

The first matched comparison kept 514 evaluation edges: 136 actual crossings and
378 non-crossings, on Maps 8 and 11. Adding reviewed water/woodland negatives to
the original 5x5 CNN improved raw correctness from **412/514 to 456/514**. False
crossing alarms fell from 83 to 45; missed actual crossings fell from 19 to 13.
At its Map 9 margin cutoff, the expanded fit accepted 261 correct empty edges
and **five incorrect empty edges**, deferring 248. It is useful for suggestions,
but is not qualified for unattended whole-hex transport verification.

A 9x9 variant scored 431/514 and offered less useful calibrated coverage; it was
not adopted. A separate 2,202-parameter color/contrast/vegetation-channel variant
was tested on an enlarged paired set and missed 90 of 136 actual crossing edges,
versus 13 for the reference on those same rows. It received no safe exploratory
empty-edge cutoff and was rejected. The optional loader mode is explicit and
tested; that experimental checkpoint is not the recommended model.

The 718 new visual approvals were then exported as **4,308 further edge labels**,
retaining the earlier reviewed batch in a combined **7,738 unique-edge corpus**.
A second paired fit tested whether these additional easy negatives helped. On
the same enlarged 628-edge evaluation set, the previous fit scored 556/628,
missing 13 real crossings; the new negative-heavy fit scored 542/628 and missed
26. Calibration also refused it an empty-edge cutoff. The selector retained the
previous checkpoint. More easy negatives alone are not the next useful change.

Candidate checkpoint retained: `expanded.npz` in the main experiment folder.
The newer `next-training-labels-combined/expanded.npz`, `expanded-wide.npz` and
`palette-crossing.npz` are rejected experiments, not upgrades to deploy.

## Candidate checks and corrections

Strict native-artwork filters checked recognizable vegetation/ground paint,
unexpected ink, all six printed sides, stroke width, source clipping and stored
positive features. All **115 readable crossing-positive control hexes** from
the held-out development boards were rejected; five additional controls lacked
complete artwork. That result is specific to this curated control set.

The frozen review queue contained 733 candidates. A 207-hex visual pilot confirmed
196 and deferred 11 with visibly erased/truncated numbering. The remaining 526
model-deferred candidates were also checked visually; four more numbering cases
were deferred. Total: **718 accepted / 15 deferred**. The number-box sanity check
added afterward is a deferral aid, not OCR identity verification and not a new
independently tested end-to-end acceptance guarantee. Model disagreement/low
margin was resolved by inspecting the original artwork, not by lowering margins.

UICFB **Terrain Key, PDF p4**, distinguishes regular grid, internal/international/
future borders, transport, waterways, cliffs, fortifications and other symbols.
The preceding visual pass had treated some broad edge outlines as empty grid
overprint. A 55-panel targeted recheck conservatively reopened 41 recent detail
approvals for border classification. Some outlines remain ambiguous; this pass
does not silently assign a border type. Only this assistant's recent detail
statuses/provenance were restored to their prior state. Terrain, transport and
manual values were retained. Their source-scoped no-crossing labels are not
labels for absent map details.

No new gameplay rules, border effects, historical geography, movement legality
or transport subtypes were implemented. The Kerch walkthrough, separate Crimean
supply fixture, counter definitions, original artwork and reference PDFs were
not edited. Reviewer defaults were not switched to experimental neural models.

## Evidence and recovery

Experiment directory: `audits/map_vision_pilot/cnn-resumed-20261127/`.

- `model_registry.json`: checkpoint choices and rejected variants.
- `dataset_report.json`, `crossing_comparison.json`, `terrain/*/palette.json`:
  dataset and matched comparison records.
- `palette-crossing.json` and `next-training-labels-combined/crossing_comparison.json`:
  explicit unsuccessful follow-ups.
- `verification-manifest.json`, native PNG sheets, `pilot_visual_review.json`,
  `cnn_visual_decisions.json`: per-panel source and visual decisions.
- `prior-review-border-audit.json`: the 41 detail reopenings with exact before/after
  records and source-key notes.
- `applied_visual_plan.json`, `verification_report.json`, `final_integrity.json`:
  intended patches, saved totals and preservation checks.
- `next-training-labels-combined/`: exported next-pass labels preserving both
  review batches. Keep board roles and physical-edge deduplication when using them.
- Batch summary: `map_batches/campaign-review-20261127-cnn-visual.json`.

Exact ZIP backups:

1. `mapping_backups/before-border-detail-reopen-20261127.zip` — before the correction.
2. `mapping_backups/before-cnn-visual-pass-20261127.zip` — corrected starting data
   before the 718 new approvals.

Both contain exact original terrain and transport bytes. The saved document was
independently compared against its backup plus only the approved patches;
`map_transport.json` remains byte-identical. No commit, push or publication occurred.

## Tests and continuation

**56 focused tests passed** after adding label provenance/export guards, split
selection and reflection identity checks, missing-number/extra-ink deferrals,
palette checkpoint compatibility, and temporary persistence/backup checks.
Automated persistence tests used synthetic temporary data, never real saved
definitions. Checkpoint parameters were checked for finite values. Live GUI
confirmation remains untested.

Manual checks: restart/reload the reviewer before saving from an open editor;
inspect Map 12 internal 1,46 (printed 0445) or Map 9 internal 24,57 (printed 1526)
for the new review provenance and preserved Steppe data. Inspect a reopened
border case, Map 8 / BK-TH / 3,16, to confirm that details remain pending.
Recount: 10,653 complete, 14,256 terrain, 10,932 details, 14,162 transport.

The next training priority is **hard positive crossings on the training boards**,
including small roads, ferries and routes close to vertices, plus explicit border/
settlement/waterway review coverage. Preserve held-out boards; do not train on
the five evaluation mistakes and then claim success on those same examples.
Draw a fresh spatial challenge before tuning the next acceptance gate.
The 92 woodland, four relief and one new-steppe preview candidates are not
verified results and need fresh source fingerprints and visual/detail review.
The 1,000 net-gain working target remains open at 323.
