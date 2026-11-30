# Crossing context experiment and 1,000 verified hexes — 2026-11-27

Saved **1,000 additional fully verified hexes**, bringing the canonical playable campaign total from **10,976 to 11,976**. Every applied key has explicit native-artwork visual signoff for its missing components. Predictions and color filters supplied review candidates.

| Component | Before | Saved after | Gain |
|---|---:|---:|---:|
| Terrain verified | 14,256 | 14,967 | 711 |
| Map details verified | 11,199 | 12,192 | 993 |
| Transport verified | 14,485 | 15,463 | 978 |
| All three verified | 10,976 | 11,976 | 1,000 |

Counts cover **34,302 unique canonical playable keys**. Three other saved entries remain excluded from campaign totals. The pass filled 710 blank terrain values and confirmed one further terrain component with matching existing values. All entries already existed; no saved row was deleted or replaced. Existing known terrain/surface values, features, verified components, unknown fields and every weather-zone field were preserved. All **65 transport connections** and the transport file bytes are unchanged.

Newly complete hexes by board: Map 11 237; Map 12 359; Map 8 38; Map 9 295; Map 3 24; Map 5 6; Map 6 41. Confirmed terrain classes: Lake/Sea 396, Desert 225, Steppe 154, Woods 81, Hills 49, Salt Marsh 36, Sandy Desert 28, Mountain 23, Clear 8.

## Visual evidence and deferrals

Adjudicated **2,657 native-artwork panels on 57 sheets**: 1,000 signoffs and 1,657 panels left pending. Other prepared panels remain unapproved. Two Woods+Lakes sheets were viewed for triage without formal signoffs; their many river cases need explicit waterway mapping. The separate crossing challenge and enlarged follow-up panels do not add whole-hex completions.

The governing visual reference is **UICFB PDF p4**, Terrain Key and Strategic Map Terrain Information. Reviewed target interiors, printed numbers, six sides and corner neighborhoods for terrain, routes, sites, water, relief and border features. Deferred positive or uncertain routes, sites, rivers/wadis/coasts, political borders, high-mountain/escarpment strokes, mixed terrain, erased numbering and incomplete grid artwork. Existing nonempty terrain conflicts were left pending.

The pale-background retrieval filter grouped some Salt Marsh artwork with Sandy Desert. Direct comparison with the UIC tuft symbols separated **36 Salt Marsh** targets from plain Sandy Desert. These corrections are explicit `confirmed_terrain` overrides for blank values; existing Sandy Desert records were not overwritten. Stony terrain and uncertain mixtures remained pending.

A secondary dark-grid screen flagged 59 approved targets. Enlarged source inspection confirmed intact printed gridlines in all 59. The screening flags were retained as evidence, with individual adjudications in `grid-followup-adjudication.json`. Visible weather codes on two follow-ups match their existing saved entries, **CC31** and **CD2**; those fields were preserved. A screening flag or neural score never supplied a verification status.

All evidence is under `audits/map_vision_pilot/cnn-context-20261127/`:

- `baseline.json`, `native-preview.json`, `relief-preview.json`: saved-file fingerprints and retrieval scope.
- `native-manifest.json`, `relief-manifest.json`: source artwork hashes, panel identities, clipping flags and before-component states.
- `native-decisions.json`: explicit signoffs, image hashes, deferred panels and manual terrain overrides.
- `verification-plan.json`: exact before-properties and approved patches for 1,000 unique keys.
- `verification_report.json`, `final-integrity.json`: saved counts and preservation checks.
- `map_batches/campaign-review-20261127-context.json`: durable batch summary outside the audit directory.

Recovery archive: `mapping_backups/before-context-visual-20261127.zip`, containing exact pre-save terrain and transport bytes. The existing atomic replacement/backup helper performed the save. Saved terrain SHA-256: `701017d72598902cd53e54e6a27eb59e26574bc422f9845ae890112f99abb2ce`. Unchanged transport SHA-256: `d590cf639e8db06ec47e165cd4b6932de62db9ec08853322a380e519ed964b9c`.

## Transport CNN changes

Added an optional native sampler with **36 pixels of approach depth** and **8 pixels beyond each vertex**, compared with the legacy depth of 24 and endpoint inset of 3. Legacy defaults remain unchanged. The new context model uses native 5×5 RGB filters and a finer **3×5 spatial pooling grid**, with mean and peak pooling: **1,090 parameters**, versus 802 in the matched narrow model. Sampling and spatial layout change together in this experiment.

Context checkpoints declare `edge-context-v1` input mode and sampling metadata. Loading requires explicit `expected_sampling=(36, -8)` acknowledgement and scoring requires a 73-row RGB strip. This prevents existing callers silently scoring the new checkpoint with the old crop. Existing RGB checkpoint loading remains compatible. Reviewer defaults and automatic verification were not changed.

Frozen input labels contain **6,420 unique physical edges**. Context-stratified caps limit previously reviewed empty additions. Board roles remain fixed: Maps 2/3/5/6/12 training, Map 9 calibration, Maps 8/11 development evaluation. Geometry and reflection-equivalent pixels are checked across roles. There were 31 unreadable paired crops and 173 cross-role pixel duplicates quarantined. The paired comparison retained **748 training edges / 1,496 reflected training views**, **506 calibration edges**, and **1,166 development evaluation edges**. Both newly fitted models used 30 epochs, eight filters, balanced updates and learning rate 0.004.

Selection used Map 9 macro recall, with fewer crossing misses as a tie-break, before fresh labels were opened. The retained reference won. Its weights remain the earlier `cnn-resumed-20261127/expanded.npz`; new fits are frozen under this pass directory.

### Known development evaluation

Maps 8/11: **260 Crossing, 906 No crossing**. These boards and examples have been used for development before; their increased empty support changes the class balance compared with older reports.

| Model | Raw correct / 1,166 | Crossings found / 260 | Empty edges correct / 906 | Correct / wrong empty calls above calibration cutoff |
|---|---:|---:|---:|---:|
| Retained reference | 1,074 | 231 | 843 | 743 / 14 |
| Matched newly trained narrow model | 1,015 | 221 | 794 | No cutoff |
| New context model | 991 | 223 | 768 | 92 / 1 |

The context model underperformed the reference on calibration and the larger development set. Its higher empty-call cutoff also reduces coverage substantially; the lower wrong-call count is not a claim of equivalent coverage.

### Fresh crossing challenge

Reserved **96 new physical edges** on training-excluded Maps 8/11 before fitting: half retrieved near known routes, half randomly retrieved from playable edges. Their identities were geometrically deduplicated against all known labels. Labeled native contexts and strips without model scores, explicitly deferring uncertain corner/vertex/overprint cases. **22 visual deferrals** and **one reflected-pixel duplicate** (queue ID 92) leave **73 usable edges: 20 Crossing, 53 No crossing**.

All model settings, weights, calibration thresholds and the selection were fixed before evaluating this challenge. All three frozen models were compared once; the results did not change the predeclared selection. The boards are familiar development boards with new edges, rather than previously unseen boards.

| Model | Raw correct / 73 | Crossings found / 20 | Empty edges correct / 53 | Correct / wrong empty calls above calibration cutoff |
|---|---:|---:|---:|---:|
| Retained reference | 64 | 15 | 49 | 27 / 5 |
| Matched newly trained narrow model | 62 | 15 | 47 | No cutoff |
| New context model | 67 | 18 | 49 | 11 / 1 |

The wider context is promising on these fresh crossings, reducing raw misses from five to two. The limited positive support and broader development regression prevent promoting it as a general replacement. The fresh challenge is now frozen evidence; future tuning needs another untouched challenge. Scope is **crossing presence**, with no transport subtype or whole-hex accuracy claim. One wrong empty acceptance remains in the context model's fresh results, so visual review is still required.

Files: `experiment.json`, `known-labels.json`, `fitting-labels.json`, `context-comparison.json`, `model-selection.json`, `fresh-queue.json`, `fresh-labels.json`, `fresh-evaluation.json`, `model_registry.json`. The experiment configuration records its initial unopened challenge state; the selection and final evaluation files record the subsequent execution stages. No further tuning followed the fresh test.

The completed map reviews export **5,868 newly approved empty-edge observations** from 978 transport-component approvals. They do not infer terrain training labels from completion. Geometric merging with retained labels produces **11,174 unique physical edges**, zero label conflicts, and preserved board roles: 6,626 training, 1,929 calibration, 2,619 evaluation. These new reviews were saved after the model comparison and were not used in the current fits. Keep negative caps and collect additional hard positive training-board examples before another fit.

## Validation and manual checks

**70 focused tests passed**, including synthetic temporary saves/backups, new-record and existing-record preservation, blank-only visual terrain overrides, manual/linked-data refusal, clipping/stale-source guards, legacy sampler compatibility, checkpoint sampling requirements, evaluation-board leakage refusal, review counts and existing CNN behavior. Persistence tests used temporary synthetic data. The seven context tests were rerun after arranging the linked-edge fixture; all passed.

Independent post-save checks reconstructed the entire saved document from the exact backup plus the 1,000 approved patches. They confirmed canonical counts; preserved known terrain/surface values, verified components, unknown fields and all weather fields; checked source-artwork and review-image hashes, ZIP integrity and transport bytes; validated future/frozen split labels; and loaded both new checkpoints with finite weights. No original artwork or reference PDFs were rewritten. No commit or push.

Live GUI interaction remains untested. Suggested manual checks after restarting `.venv/Scripts/python.exe main.py`:

1. Inspect Map 11 FB-PE:2021 (internal 1,71): Water / Lake/Sea, all three components Verified, existing weather zone MW retained.
2. Inspect Map 12 FB-SE:2509 (internal 37,67): Land / Salt Marsh with the pale tuft pattern, all components Verified, existing weather zone CD retained.
3. Inspect Map 3 FB-RH:2126 (internal 71,33): Woods, all components Verified, existing weather zone SA28 retained. Nearby lake glyphs remain separate from this target.
4. Inspect an entry under `pending` in `native-decisions.json`, especially a river/border case or an existing terrain conflict. Its pending component should remain pending and its entered values should be retained.
5. Check the transport editor's existing 65 links. No new route connection was created by this empty-crossing pass.
