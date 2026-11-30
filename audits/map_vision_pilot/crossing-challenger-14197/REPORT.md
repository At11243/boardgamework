# Transport crossing challenger for the 14,197-hex checkpoint

**Keep the active review configuration. Use the challenger for opt-in ranking.** Against the retained experimental baseline, the frozen challenger produced 343 fewer false alerts and found 34 more crossings across 5,702 board-held-out development edges. It issued 309 fewer alerts. Against the prior experimental setting it found 49 more crossings, generating 21 more alerts overall. The latter misses the predeclared promotion condition that total alerts also fall against that setting. Mapped broad-gauge crossings regressed, and five positives landed in the lowest priority band.

The reloadable artifact is **wide/wide.npz** with **freeze.json**. Run **review.py** to apply both the reflection convention and the calibrated thresholds. The documented campaign proposal bundle still uses **tmp/aligned_pass/review_candidate/transport.npz** (SHA-256 89bc58888b0971b3dc68b50fd8460fbbe9de10c5bf4621b859f54887534e8475). That bundle lists Map 9 in its training metadata and has a separate agreement and deferral pipeline. The binary benchmark incumbent is **cnn-expansion-routes-20261127/baseline.npz** at zero. The route-ranking pilot also explicitly loads the older expanded checkpoint. No bundle, classifier defaults, thresholds or map records were replaced.

## Expanded board-held-out development evaluation

Each row scores the identical 711 crossings and 4,991 empty edges. False-alert rate uses actual empties as its denominator. Average precision (AP) integrates the precision-recall staircase with tied scores grouped.

| Operating point | True positives | False alerts | Misses | True negatives | False-alert rate | Miss rate | Recall | Precision | AP |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Retained benchmark, 0 | 629 | 472 | 82 | 4,519 | 9.46% | 11.53% | 88.47% | 57.13% | .757 |
| Prior experiment, −0.5 | 614 | 157 | 97 | 4,834 | 3.15% | 13.64% | 86.36% | 79.64% | .800 |
| Challenger, −0.663930 | 663 | 129 | 48 | 4,862 | 2.58% | 6.75% | 93.25% | 83.71% | .912 |
| Retained benchmark at matched Map 9 miss budget, −2.232864 | 663 | 976 | 48 | 4,015 | 19.56% | 6.75% | 93.25% | 40.45% | .757 |

| Board | Edges / actual crossings | Baseline FP / FN | Prior FP / FN | Challenger FP / FN | Challenger recall / precision |
|---|---:|---:|---:|---:|---:|
| Map 8 | 2,361 / 520 | 224 / 53 | 67 / 68 | 60 / 33 | 93.65% / 89.03% |
| Map 11 | 3,341 / 191 | 248 / 29 | 90 / 29 | 69 / 15 | 92.15% / 71.84% |
| Map 9 calibration | 3,597 / 497 | 231 / 91 | 66 / 91 | 40 / 24 | 95.17% / 92.20% |

At a budget of 570 highest-ranked edges, reviewers would encounter 530 crossings with the challenger, 491 with the prior experiment and 453 with the baseline. At 1,140 edges those counts are 689, 662 and 632. These are workload proxies. Reviewer time and map-wide prevalence were not measured.

The Map 9 positive with the lowest challenger margin set the lower-priority boundary at −6.229142. On Maps 8/11 the challenger returned **792 alerts** (663 actual crossings), **3,100 abstentions** (43 crossings) and **1,810 lower-priority edges** (5 crossings, all on Map 8). Every band requires artwork review. Mean inference time on already sampled RGB strips was 0.572 ms/edge for the challenger, 0.773 for baseline and 0.568 for the prior model, through the ordinary loader with two reflected views. Timings exclude artwork I/O, sampling and reviewer actions and reflect a single local pass.

## Older benchmark replay

Fresh inference from native artwork and the two frozen older checkpoints exactly reproduced every archived signed margin. Corrected physical-edge labels supplied the truth. Replaying the archived Map 9 grid selected expanded weight 1.0 and offset −0.5. On its original 3,896 edges and 260 crossings, the baseline had 236 TP, 369 FP, 24 FN and 3,267 TN. The prior setting had 235 TP, 126 FP, 25 FN and 3,510 TN. These results describe the historical experiment. The expanded evaluation above has different membership.

## Corpus, exclusions and fitting

Read-only canonical recount of the exact pre-pass backup and live campaign returned 13,299 then 14,197 complete out of 34,302 playable hexes. Live terrain, details and transport totals are 15,819, 14,349 and 17,633. The saved integrity pass covers 54 saves/corrections. The experiment verified the live hashes against that report. It took the physical-edge union of the corrected older export, the 116 later Map 9 observations and the 4,868 new edges from 894 explicit transport reviews. The five reopened approvals are excluded from the new export. The union matched the merged corpus on identities and labels. No raw superseded label export entered fitting. The older baseline and prior weights carry the limitations of their original training and screening.

| Role | Original edges | Included edges | Included crossings |
|---|---:|---:|---:|
| Fitting, Maps 2/3/6/12 | 9,051 | 5,568 | 488 |
| Whole-board internal validation, Map 5 | 1,634 | 1,152 | 98 |
| Calibration, Map 9 | 4,053 | 3,597 | 497 |
| Evaluation, Maps 8/11 | 5,738 | 5,702 | 711 |

**split.json** records membership, reason(s), matching row ID, physical representative, label, strip geometry and reflection-invariant hash. All readable strips span 49 × 69 native RGB pixels. The existing sampler uses integer-rounded coordinates along a physical edge tangent and normal, depth 24 each way, and a 3-pixel endpoint inset. Vertices rounded to 0.001 source pixel identify undirected physical sides within a board. Board roles have separate original image files and hashes. The entire validation board is spatially separate from fitting. No neighboring crop of the same original image can straddle two roles.

Before fitting, the pixel screen compared all four reflection-equivalent full strips using SHA-256. It also compared translated overlapping 40 × 56 tiles at nine offsets using 5 × 7 RGB block means, two offsets for quantization in bins of 12 RGB intensity units and both-axis reflections. A matching tile descriptor conservatively quarantines the lower-priority observation even when the full strips differ. Full and partial comparisons cover horizontal training augmentation and direction reversal. This heuristic can discard independent repeated flat artwork and can miss displaced, recolored or rescaled copies. Physical roles never move. Evaluation takes precedence over calibration, then validation, then fitting. Calibration duplicates of evaluation are excluded from threshold selection.

Of 20,476 edges, 393 were clipped, 15 had explicit retained transport conflicts, 776 matched a full strip and 3,273 matched a partial descriptor (first exclusion reason per edge). All 36 evaluation exclusions were clipped or explicitly disputed. The split manifest gives each specific conflict and each duplicate witness. No label was derived from a prediction. The campaign queue and both map documents matched their initial SHA-256 values after evaluation.

Native NumPy training used this machine's 16 physical CPU cores as the available hardware, with single-thread BLAS requested for repeatability. PyTorch was absent. Seed 14197, NumPy 2.5.4, Python 3.14.6 and PySide6 6.11.2 are recorded with host details in **inputs.json**. No external data or pretrained weights entered the challenger. The RGB transform subtracts each row's median from that strip and scales by 2/255. It has no corpus-fitted parameters. Kernels and heads learned only from fitting boards. Horizontal reflections were sampled with probability 0.5 during fitting and averaged at inference. No subtype or gauge target was trained.

Three single-convolution, stride-2 ReLU models pooled both means and maxima over a 2 × 3 spatial grid. Short receptive fields test fine strokes while wider filters can follow bends and approach strokes. Training used cross-entropy and Adam with learning rate 0.002, 40 batches per epoch, 10 positives and 22 negatives per batch. For the two larger models, six negative slots sampled the top-scoring 200 of 1,000 training negatives mined every two epochs. The smaller model sampled all negative slots uniformly. The 3 × 3 and 5 × 5 models used 12 filters over 16 epochs. The 7 × 7 model used 16 filters over 64 epochs, an extension based on internal validation. These comparisons vary capacity, mining and training duration together.

Map 5 selected epochs and architecture by fewest false alerts at ≥95% recall, breaking ties by AP. The 3 × 3, 5 × 5 and 7 × 7 winners had 686, 68 and 37 false alerts respectively, each allowing four misses. Their epochs were 13, 14 and 51, with AP .660, .826 and .885. Map 9 then selected the highest inclusive challenger cutoff allowing at most the baseline miss count, capped at 5% of positives (24 misses). Architecture, checkpoint hashes, split hash, operating point, abstention floor and promotion condition were frozen before final scoring. Curated Maps 8/11 have been inspected historically. Neither board supplied gradients, variant choices, early stopping or thresholds.

## Artwork errors worth reviewing

These overlapping slices use explicit saved link types or owner-hex metadata for descriptive context only. A named owner is an imperfect proxy for lettering on the particular side. Frozen evaluation counts include the observations subsequently flagged for re-review.

| Context | Baseline FP / FN | Challenger FP / FN | Actual crossings / sample |
|---|---:|---:|---:|
| Waterway, water or coastal context | 166 / 0 | 33 / 1 | 12 / 2,095 |
| Mapped border on this side | 0 / 0 | 1 / 0 | 0 / 42 |
| Owner with at least three mapped exits | 9 / 10 | 0 / 1 | 58 / 98 |
| Owner with a point of interest | 21 / 28 | 2 / 8 | 124 / 315 |
| Named settlement or port on owner | 23 / 32 | 2 / 8 | 140 / 350 |
| Mapped tracks | 0 / 48 | 0 / 11 | 151 / 151 |
| Mapped roads | 0 / 9 | 0 / 3 | 48 / 48 |
| Mapped broad-gauge rail | 0 / 4 | 0 / 15 | 191 / 191 |

1. Inspect Map 8 FB-PF (29,59) side 3 and (32,59) side 0 for grey railway near Tarnopol and Trembowla. The latter crosses close to a vertex. Start here because the rail regression persists despite the aggregate gain.
2. Trace both endpoints of Map 8 FB-PF (33,61), sides 4 and 1, and (32,70), side 1. These mapped tracks fell below the low-priority boundary. Woods, POI lettering, ticks and an adjacent dashed approach make side attribution difficult. **post-evaluation-holds.json** quarantines five low-priority positives from future reuse pending independent wider-scale artwork review. Their original targets remain in the frozen score.
3. Compare Map 11 MN-PE (42,70), sides 4 and 0. Both missed tarmac-road examples run through pale relief shading at a corner. At Map 8 FB-QF (25,86), side 2, follow the printed approach through the Bromlya junction/POI.
4. Examine Map 11 MN-PD (47,52), side 4, where sea lettering spans the sampled edge, and Map 11 MN-QE (35,93), side 2, where lettering overlaps a river. Compare the false alert at Map 8 FB-QF (40,93), side 0, where a thick border follows the shared side. The border slice contains no positives and cannot estimate recall.
5. Compare the neighboring sides of Map 8 FB-PF (32,53) against both endpoints of the tied railway. The two classifications err in opposite directions at the bend. Use the original full board and **UICFB.pdf, PDF page 4** for the side geometry, solid/dashed roads and tracks, and grey/black rail styles. The binary output cannot distinguish any of these subtypes.

**error-panels-1.png** and **error-panels-2.png** show 36 selected native contexts. Magenta rings mark the two endpoints. **error-slices.json** lists every binary error, its scores and available context. **precision-recall.csv** contains the tied-score PR points, and **evaluation.json** and **calibration.json** include every signed prediction and per-board confusion counts. Threshold transfer to unreviewed artwork, GUI integration and actual minutes saved remain untested.

## Reproduce or use the checkpoint

Run from the repository root in PowerShell. All output goes into the fresh directory. The audit source scripts can be reused in place.

```powershell
$src = 'audits/map_vision_pilot/crossing-challenger-14197'
$out = 'audits/map_vision_pilot/crossing-challenger-14197-reproduction'
New-Item -ItemType Directory $out -ErrorAction Stop
$env:PYTHONPATH = '.'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:TMPDIR = (Resolve-Path tmp).Path
$py = '.venv/Scripts/python.exe'
& $py "$src/corpus.py" $out
& $py "$src/screen.py" $out
& $py "$src/train.py" $out
& $py "$src/wide.py" $out
& $py "$src/evaluate.py" $out historical
& $py "$src/evaluate.py" $out calibration
& $py "$src/evaluate.py" $out evaluation
& $py "$src/diagnose.py" $out
& $py "$src/summarize.py" $out
& $py "$src/replay.py" $out
& $py "$src/test_challenger.py"
& $py -m unittest audit_tools.test_review_training audit_tools.test_model_agreement audit_tools.test_transport_cnn audit_tools.test_context_review
```

For a manual smoke test, the following command samples the original Map 8 edge, checks the frozen checkpoint digest and returns **lower priority** with signed margin approximately **−11.69745**. Inspect both marked endpoints on panel 15154. This is one of the adjudicated positives that deserves independent re-review.

```powershell
$env:PYTHONPATH = '.'
.venv/Scripts/python.exe audits/map_vision_pilot/crossing-challenger-14197/review.py 'Map 8' FB-PF 32 70 1
```

Two new temporary-fixture tests passed for split priority, reflected/translated sampling, sampler shape, finite weights, digest and board guards, deterministic reload and batch/ordinary-loader parity. All 32 focused existing tests passed with temporary fixtures rooted in the workspace. The initial run using the sandbox's system temp folder encountered five fixture permission errors. No campaign data served as a persistence fixture.

An independent temporary-directory retraining run reproduced the SHA-256 of all three candidate checkpoints byte for byte and reproduced every validation history entry. The selected 7 × 7 checkpoint SHA-256 is **21ab43798425da3babd332ba2e52fce0080c575eb0caec59b581fca8852c5fec**. See **reproducibility.json** for the three hashes and **artifact-hashes.json** for source, crop cache, split, selection and result digests.
