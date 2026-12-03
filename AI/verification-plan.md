# Campaign hex verification backlog

## Resume on another computer

Update the project before opening the map editor. Follow the [source artwork guide](../docs/source-artwork.md) for the eight calibrated board images under `assets/maps/`. Restore the original `reference/charts/UICFB.pdf` by private transfer before using its printed key to sign off visual reviews. Git carries the saved terrain and transport, the component queue, recent text review receipts, selected deferrals and candidate-model weights.

Run `.venv/Scripts/python.exe rapid_map_reviewer.py --blind-review` for a fresh visual review. Match the canonical key and the six sides against the original board and the UICFB terrain key on PDF page 4. Keep terrain, map detail and transport approvals separate. Leave ambiguous readings pending and check both ends of shared crossings. Start with the [current queue](verification-queue.json) and [unresolved cases from the latest pass](../audits/map_vision_pilot/target27100/remaining-deferrals.json).

To generate a fresh native candidate scan or a Woods suggestions preview, run these commands from the repository root. Install NumPy in the existing `.venv` for the CNN preview. Choose fresh output filenames for later runs.

```powershell
New-Item -ItemType Directory -Force tmp | Out-Null
.venv/Scripts/python.exe -m audit_tools.campaign_review --output tmp/desktop-native.json
.venv/Scripts/python.exe -m audit_tools.preview_woods --queue tmp/desktop-native.json --model audits/map_vision_pilot/cnn-woods-20261126 --output tmp/desktop-woods.json
```

`--assisted-review` enables shared-edge evidence in the reviewer. To reproduce historical evidence and exact replays, privately transfer `mapping_backups/` and the original review panels under `audits/map_vision_pilot/` with their folder structure. Older full review snapshots and generated pixel caches can also be transferred privately if needed for reproducing previous experiments. Review previews and model scores leave approval to the reviewer.

## Current verification pass

The live save has **26,129 of 34,302** canonical playable hexes Verified for terrain, map details and transport. The pass added **29** from the recounted **26,100** baseline. **971** remain toward the **27,100** target. The saved component totals are **26,632** terrain, **26,145** map details and **29,244** transport.

The review used original board PNGs and UICFB PDF page 4. Four backed-up saves recorded reviewed terrain, settlement symbols, shared borders and river sides. Shared features were corroborated at both playable endpoints. The recorded revisions to old populated fields matched the original Suggested import. The transport file and its 11,388 connections are byte-identical to the recounted baseline. [Integrity recount and receipt paths](../audits/map_vision_pilot/target27100/integrity-recount.json) · [Deferrals](../audits/map_vision_pilot/target27100/remaining-deferrals.json)

The 59 focused map checks passed. Open Campaign loaded all eight boards offscreen and matched the saved counts. Interactive desktop verification remains pending. Recount saved files and receipts with `.venv/Scripts/python.exe -B -m audits.map_vision_pilot.target27100.recount` after privately transferring the native panels and manifests under `tmp/target27100/`, the protected-key ledger under `tmp/target27078/`, and the backups named in the recount. The guarded import comparison uses the historical `67acddb` and `8fc849c` map revisions from the local staging history. [Campaign smoke test](../audits/map_vision_pilot/target27100/live-campaign-smoke.json)

## Checkpoint at 26,100

The prior checkpoint had **26,100 of 34,302** canonical playable hexes Verified for terrain, map details and transport. The pass added **22** from **26,078** toward its **27,078** target. The separate totals were **26,606** terrain, **26,116** map details and **29,244** transport.

The replay checked 11 review receipts and 0 intervening saves. It reproduced terrain and transport byte for byte and matched the saved queue. All 11,380 pre-pass transport records were preserved. The deferral log records 6 pending cases. [Integrity recount](../audits/map_vision_pilot/target27078/integrity-recount.json) [Deferral log](../audits/map_vision_pilot/target27078/remaining-deferrals.json) The follow-up records a protected ferry approach, a conflicting terrain value and five exposed map margins. [Map cases that need a ruling](../audits/map_vision_pilot/target27078/review-followup.md)

Review used the original board PNGs and UICFB PDF page 4. New shared crossings required compatible artwork at both endpoints. To reproduce the replay, privately transfer the receipt-referenced panels and manifests in `tmp/target27078/`, the recovery archives in `mapping_backups/`, original board PNGs and UICFB. Run `.venv/Scripts/python.exe -B -m audits.map_vision_pilot.target27078.replay` with one `--rebase BEFORE AFTER` for every external edit window listed in the integrity recount.

The normal Open Campaign entry point loaded all eight boards offscreen and matched the saved counts. Interactive desktop verification remains untested. [Campaign smoke test](../audits/map_vision_pilot/target27078/live-campaign-smoke.json)

## Checkpoint at 26,078

The prior checkpoint had **26,078 of 34,302** canonical playable hexes Verified for terrain, map details and transport. This pass added **271** from **25,807**. The pass targets **26,807**. The separate totals are **26,598** terrain, **26,102** map details and **29,230** transport.

The replay checked 46 review receipts and 0 intervening saves. It reproduced terrain and transport byte for byte and matched the saved queue. All 11,024 pre-pass transport records were preserved. The deferral log records 60 pending cases. [Integrity recount](../audits/map_vision_pilot/target26807/integrity-recount.json) [Deferral log](../audits/map_vision_pilot/target26807/remaining-deferrals.json) The follow-up records native examples of unresolved directional relief and conflicting saved shared sides. [Map cases that need a ruling](../audits/map_vision_pilot/target26807/review-followup.md)

Review used the original board PNGs and UICFB PDF page 4. New shared crossings required compatible artwork at both endpoints. To reproduce the replay, privately transfer the receipt-referenced panels and manifests in `tmp/target26807/`, the recovery archives in `mapping_backups/`, original board PNGs and UICFB. Run `.venv/Scripts/python.exe -B -m audits.map_vision_pilot.target26807.replay` with one `--rebase BEFORE AFTER` for every external edit window listed in the integrity recount.

The normal Open Campaign entry point loaded all eight boards offscreen and matched the saved counts. Interactive desktop verification remains untested. [Campaign smoke test](../audits/map_vision_pilot/target26807/live-campaign-smoke.json)

## Checkpoint at 25,807

The prior checkpoint had **25,807 of 34,302** canonical playable hexes Verified for terrain, map details and transport. This pass added **50** from **25,757**. The separate totals are **26,385** terrain, **25,833** map details and **28,924** transport.

The replay checked 15 review receipts and 0 intervening saves. It reproduced terrain and transport byte for byte and matched the saved queue. All 11,020 pre-pass transport records were preserved. The deferral log records 4 pending cases. [Integrity recount](../audits/map_vision_pilot/target25807/integrity-recount.json) [Deferral log](../audits/map_vision_pilot/target25807/remaining-deferrals.json)

Review used the original board PNGs and UICFB PDF page 4. New shared crossings required compatible artwork at both endpoints. To reproduce the replay, privately transfer the receipt-referenced panels and manifests in `tmp/target25807/`, the recovery archives in `mapping_backups/`, original board PNGs and UICFB. Run `.venv/Scripts/python.exe -B -m audits.map_vision_pilot.target25807.replay` with one `--rebase BEFORE AFTER` for every external edit window listed in the integrity recount.

The normal Open Campaign entry point loaded all eight boards offscreen and matched the saved counts. Interactive desktop verification remains untested. [Campaign smoke test](../audits/map_vision_pilot/target25807/live-campaign-smoke.json)

## Checkpoint at 25,757

The prior checkpoint had **25,757 of 34,302** canonical playable hexes Verified for terrain, map details and transport. This pass added **60** from **25,697**. The pass targets **26,197**. The separate totals are **26,336** terrain, **25,783** map details and **28,890** transport.

The replay checked 28 review receipts and 0 intervening saves. It reproduced terrain and transport byte for byte and matched the saved queue. All 11,006 pre-pass transport records were preserved. The deferral log records 9 pending cases. [Integrity recount](../audits/map_vision_pilot/target26197/integrity-recount.json) [Deferral log](../audits/map_vision_pilot/target26197/remaining-deferrals.json)

Review used the original board PNGs and UICFB PDF page 4. New shared crossings required compatible artwork at both endpoints. To reproduce the replay, privately transfer the receipt-referenced panels and manifests in `tmp/target26197/`, the recovery archives in `mapping_backups/`, original board PNGs and UICFB. Run `.venv/Scripts/python.exe -B -m audits.map_vision_pilot.target26197.replay` with one `--rebase BEFORE AFTER` for every external edit window listed in the integrity recount.

The normal Open Campaign entry point loaded all eight boards offscreen and matched the saved counts. Interactive desktop verification remains untested. [Campaign smoke test](../audits/map_vision_pilot/target26197/live-campaign-smoke.json)

## Checkpoint at 25,697

The prior checkpoint had **25,697 of 34,302** canonical playable hexes Verified for terrain, map details and transport. This pass added **2,000** from **23,697**. The separate totals are **26,281** terrain, **25,723** map details and **28,873** transport.

The replay checked 310 review receipts and 0 intervening saves. It reproduced terrain and transport byte for byte and matched the saved queue. All 9,730 pre-pass transport records were preserved. The deferral log records 2,095 pending cases. [Integrity recount](../audits/map_vision_pilot/target24197/integrity-recount.json) [Deferral log](../audits/map_vision_pilot/target24197/remaining-deferrals.json) The follow-up documents printed tracks on Maps 3, 5 and 6 and river widths on Map 6 that require reconciliation with earlier Verified records. [Shared-side follow-up](../audits/map_vision_pilot/target24197/transport-followup.md)

Review used the original board PNGs and UICFB PDF page 4. New shared crossings required compatible artwork at both endpoints. To reproduce the replay, privately transfer the receipt-referenced panels and manifests in `tmp/target24197/`, the recovery archives in `mapping_backups/`, original board PNGs and UICFB. Run `.venv/Scripts/python.exe -B -m audits.map_vision_pilot.target24197.replay` with one `--rebase BEFORE AFTER` for every external edit window listed in the integrity recount.

The normal Open Campaign entry point loaded all eight boards offscreen and matched the saved counts. Interactive desktop verification remains untested. [Campaign smoke test](../audits/map_vision_pilot/target24197/live-campaign-smoke.json)

## Checkpoint at 22,697

The prior checkpoint had **22,697 of 34,302** canonical playable hexes Verified for terrain, map details and transport. This pass added **1,000** from **21,697**. The separate totals are **23,523** terrain, **22,732** map details and **25,807** transport.

The replay checked 141 review receipts and 3 intervening saves for Nordic rail and the [settlement spelling correction](../audits/map_vision_pilot/target22697/settlement-encoding-correction.json). It reproduced terrain and transport byte for byte and matched the saved queue. All 6,609 pre-pass transport records were preserved. The deferral log records 1,085 pending cases. [Integrity recount](../audits/map_vision_pilot/target22697/integrity-recount.json) [Deferral log](../audits/map_vision_pilot/target22697/remaining-deferrals.json) The [transport follow-up](../audits/map_vision_pilot/target22697/transport-followup.md) records an earlier Map 6 status with a visible track missing from the saved links.

Review used the original board PNGs and UICFB PDF page 4. New shared crossings required compatible artwork at both endpoints. This pass excluded Maps 3 and 5 and their incident transport edges while Nordic rail work was in progress. To reproduce the replay, privately transfer the receipt-referenced panels and manifests in `tmp/target22697/`, the recovery archives in `mapping_backups/`, original board PNGs and UICFB. Run `.venv/Scripts/python.exe -B -m audits.map_vision_pilot.target22697.replay` with one `--rebase BEFORE AFTER` for every external edit window listed in the integrity recount.

The normal Open Campaign entry point loaded all eight boards offscreen and matched the saved counts. Interactive desktop verification remains untested. [Campaign smoke test](../audits/map_vision_pilot/target22697/live-campaign-smoke.json)

## Checkpoint at 21,697

The prior checkpoint had **21,697 of 34,302** canonical playable hexes Verified for terrain, map details and transport. This pass added **500** from **21,197**. The separate totals are **22,641** terrain, **21,736** map details and **24,356** transport.

The replay checked 63 review receipts and 6 intervening opening-control or supply edits. It reproduced terrain and transport byte for byte and matched the saved queue. All 6,247 pre-pass transport records were preserved. The deferral log records 371 pending cases. [Integrity recount](../audits/map_vision_pilot/target21697/integrity-recount.json) [Deferral log](../audits/map_vision_pilot/target21697/remaining-deferrals.json)

Review used the original board PNGs and UICFB PDF page 4. New shared crossings required compatible artwork at both endpoints. The latest pass excluded Map 5, the reserved Soviet supply corridor and the Axis source-hex changes. To reproduce the replay, privately transfer the receipt-referenced panels and manifests in `tmp/target21697/`, the recovery archives in `mapping_backups/`, original board PNGs and UICFB. Run `.venv/Scripts/python.exe -B -m audits.map_vision_pilot.target21697.replay` with one `--rebase BEFORE AFTER` for every external edit window listed in the integrity recount.

The normal Open Campaign entry point loaded all eight boards offscreen and matched the saved counts. Interactive desktop verification remains untested. [Campaign smoke test](../audits/map_vision_pilot/target21697/live-campaign-smoke.json)

## Checkpoint at 21,197

The prior checkpoint had **21,197 of 34,302** canonical playable hexes Verified for terrain, map details and transport. This pass added **1,000** from **20,197**. The separate totals are **22,185** terrain, **21,236** map details and **23,873** transport.

The [integrity recount](../audits/map_vision_pilot/target21197/integrity-recount.json) replayed 141 exact backups. It compared the saved terrain and transport byte for byte, checked the source artwork and the current queue, and preserved all 5,098 prior transport records. The [deferral log](../audits/map_vision_pilot/target21197/remaining-deferrals.json) records 584 pending cases.

Review used original board PNGs and UICFB PDF page 4. The printed weather overlay was checked on both approaches where it had produced a false river suggestion. Each correction required exact importer provenance for the original affected values. For replay, privately transfer the receipt-referenced panels and manifests in `tmp/target21197/`, recovery archives in `mapping_backups/`, original board PNGs and UICFB. Run `.venv/Scripts/python.exe -B -m audits.map_vision_pilot.target21197.replay` from the project root.

The normal Open Campaign entry point loaded all eight boards offscreen and matched the saved counts. Interactive desktop verification remains untested. [Campaign smoke test](../audits/map_vision_pilot/target21197/live-campaign-smoke.json)

## November 30 checkpoint at 20,197

The prior checkpoint had **20,197 of 34,302** canonical playable hexes Verified for terrain, map details and transport. The pass added **1,000** from a baseline of **19,197**. The separate totals are **21,383** terrain, **20,304** map details and **22,785** transport.

The [integrity recount](../audits/map_vision_pilot/target20197/integrity-recount.json) links 94 batch receipts and exact archives. Replay checked both live files byte for byte, the chart and source panels, reciprocal details, and the [current queue](verification-queue.json). All 4,272 pre-pass links were preserved and 826 independently read native links were appended. The [recorded deferrals](../audits/map_vision_pilot/target20197/remaining-deferrals.json) give 555 pending cases with specific conflicts or artwork concerns.

Review used original board PNGs and UICFB PDF page 4. DINO ranked candidates for direct inspection of all six approaches. For exact replay, privately transfer the receipt-referenced evidence under `tmp/target20197/`, the exact recovery archives under `mapping_backups/`, the board PNGs and the chart. Run `.venv/Scripts/python.exe -B -m audits.map_vision_pilot.target20197.replay` from the project root.

The normal Open Campaign entry point loaded all eight boards offscreen, reproduced all five saved counts and drew the terrain and transport overlays. The 35 focused map review, water transport, and queue tests passed. Interactive desktop verification remains untested. For a spot check, reopen the campaign, find Map 5 BK-TH 57,20 (Silkeborg), and confirm all three components show Verified. On Map 5 FB-PG 27,58, compare the Minor River overlays with their opposite sides. [Campaign smoke test](../audits/map_vision_pilot/target20197/live-campaign-smoke.json)

## November 30 verification checkpoint

The prior November 30 checkpoint had **19,197 of 34,302** canonical playable hexes Verified for terrain, map details and transport. The pass added **1,000** from a baseline of **18,197**. The separate totals are **20,409** terrain, **19,304** map details and **21,793** transport.

The [integrity recount](../audits/map_vision_pilot/target19197/integrity-recount.json) links 144 batch receipts and exact archives. Replay checked both live files byte for byte, the chart and source panels, reciprocal details, and the [current queue](verification-queue.json). All 3,521 pre-pass links were preserved and 751 independently read native links were appended. The [recorded deferrals](../audits/map_vision_pilot/target19197/remaining-deferrals.json) give 159 pending cases with specific conflicts or artwork concerns.

Review used original board PNGs and UICFB PDF page 4. DINO ranked candidates for direct inspection of all six approaches. For exact replay, transfer private evidence and the recovery archives in their recorded locations alongside the saved data. Run `.venv/Scripts/python.exe -B -m audits.map_vision_pilot.target19197.replay`.

The normal Open Campaign entry point loaded all eight boards offscreen, reproduced all five saved counts and drew the terrain and transport overlays. Interactive desktop verification remains untested. [Campaign smoke test](../audits/map_vision_pilot/target19197/live-campaign-smoke.json)

## November 29 verification checkpoint

The prior November 29 checkpoint had **18,197 of 34,302** canonical playable hexes Verified for terrain, details and transport. The pass added exactly **1,000** from a baseline of **17,197**. The separate totals are **19,449** terrain, **18,304** map details and **20,683** transport.

The [integrity recount](../audits/map_vision_pilot/target18197/integrity-recount.json) links 29 batch receipts and exact recovery archives. It replayed the live terrain and transport files byte for byte. All 3,482 original transport links were preserved and 39 visually verified links were appended. The current [queue](verification-queue.json) matches the saved terrain digest. The [560 recorded pending keys](../audits/map_vision_pilot/target18197/remaining-deferrals.json) keep protected opposite endpoints and unresolved artwork pending.

The pass used original native board crops and the private UICFB terrain key on PDF page 4. Changes to historic Suggested terrain required exact provenance from the original automated terrain batch. Richer artwork can be found in the remaining northern panels, including overlapping routes, settlements, boundaries and shoreline features. For a full replay, privately transfer the receipt-referenced panels and manifests under `tmp/target18197/` along with `mapping_backups/` and the board images. From the project root, run `.venv/Scripts/python.exe -B -m audits.map_vision_pilot.target18197.replay`. The 35 focused map review and queue checks passed. The normal Open Campaign entry point loaded all eight boards offscreen and drew the terrain and transport review overlays. An interactive desktop check remains untested. [Campaign smoke test](../audits/map_vision_pilot/target18197/live-campaign-smoke.json)

## Saved canonical checkpoint — 2026-11-28, third 1,000-hex pass

The live recount rose from **16,197** to **17,197 of 34,302** canonical playable hexes with terrain, map details and transport all Verified. The net gain was **1,000** across 15 backed-up saves and about 53 minutes of elapsed time. The component totals are **18,265** terrain, **17,304** map details and **20,132** transport. The final batch saved 18 artwork reviews to reach the target exactly.

The [integrity recount](../audits/map_vision_pilot/target17197/integrity-recount.json) replayed both live documents from the exact recovery archives, checked new paired features and verified 104 artwork references. It lists each receipt and the corresponding archive under `mapping_backups/`. The [112 recorded deferrals](../audits/map_vision_pilot/target17197/remaining-deferrals.json) include protected opposite endpoints, overlapping river and boundary ink, clipped grid numbers and unclear terrain textures. The [live queue](verification-queue.json) has been refreshed. Northern corrections used direct native artwork and were limited to unchanged historic bulk terrain suggestions and machine-entered empty waterway defaults on unverified endpoints.

Startup had rejected a sparse hexside with an omitted waterway field. The loader now accepts omitted fields and validates explicit values. Eighteen focused tests passed, and the normal Open Campaign path loaded all eight boards offscreen from the final saved files. The smoke test sampled the actual terrain and transport foregrounds and matched both input hashes before and after. Interactive desktop confirmation remains untested. See the [loader diagnosis](../audits/map_vision_pilot/target17197/terrain-loading-regression.md) and [closing smoke test](../audits/map_vision_pilot/target17197/live-campaign-smoke.json).

## Saved canonical checkpoint — 2026-11-28, second 1,000-hex pass

The second pass increased the live count from **15,197** to **16,197 of 34,302** unique playable hexes with terrain, map details and transport all Verified. The net gain was **1,000**. The saved component totals are **17,356** terrain, **16,304** map details and **19,683** transport. The final detail batch applied 27 reviews to hit the target exactly. The [full closing preview](../audits/map_vision_pilot/blind-72-review/river_crossing_details_ak-preview.json) retains the other ready and deferred detail reviews.

Before campaign edits, the separate 72-edge subtype packet recorded **69 crossings, two no-crossings and one deferred edge**. The Spitsbergen lettering and its white outline obscured that edge. The blind observations were frozen before consulting the retrieval ledger. The packet contributed zero campaign completions. See the [frozen packet](../audits/map_vision_pilot/blind-72-review/frozen-observations.json) and [post-freeze results](../audits/map_vision_pilot/blind-72-review/post-freeze-summary.json).

The [second-pass integrity report](../audits/map_vision_pilot/blind-72-review/second-pass-integrity.json) lists the live recount, evidence records and recovery ZIP for each of the 37 saves. The [deferral log](../audits/map_vision_pilot/blind-72-review/second-pass-deferrals.json) gives the reasons and canonical keys for pending records. The [verification queue](verification-queue.json) names the remaining components. Thirteen focused offscreen map-review checks passed. Interactive map-editor reload remains untested.

## Saved canonical checkpoint — 2026-11-28, first 1,000-hex pass

The pass increased the live count from **14,197** to **15,197 of 34,302** unique playable hexes with terrain, map details and transport all Verified. The net gain was **1,000**. The saved component totals were **16,476** terrain, **15,305** map details and **18,637** transport. The result includes the independent terrain and detail checks performed on the blind sample.

The 36-hex sample has 216 frozen side observations covering 213 distinct physical edges. Sixteen edges remain visually deferred. The narrow model produced four false crossing alerts and three misses on the 134 adjudicated edges scored by both models. The two-view model produced three false alerts and two misses on the same edges. All 12 hexes with six scores in both models had a visible crossing that both models prioritized. See the [frozen observations](../audits/map_vision_pilot/blind-15197-review/frozen-observations.json) and [model comparison](../audits/map_vision_pilot/blind-15197-review/frozen-sample-comparison.json).

The [integrity report](../audits/map_vision_pilot/blind-15197-review/integrity-recount.json) records the complete batch chain and exact backup archives. The [remaining deferrals](../audits/map_vision_pilot/blind-15197-review/remaining-deferrals.json) include artwork masks, unresolved route types and saved conflicts. Three Sandy Desert signoffs from this pass were corrected to Salt Marsh after comparison with UICFB PDF page 4. The saved batch history retains the original signoffs and the correction.

## Saved canonical checkpoint — 2026-11-27, target 14,197 complete

Live recount: **14,197 / 34,302** unique canonical playable hexes have terrain, map details and transport all Verified. This pass gained **898** from the recounted 13,299 baseline. Remaining to this assignment's target: **0**; remaining for the entire campaign: **20,105**. The earlier 14,011 milestone was intermediate and was passed.

Component totals: terrain **15,819**, map details **14,349**, transport **17,633**. Live missing-component queue: transport only 152; details only 126; details+transport 1,344; terrain+details 3,310; all three 15,173. Recompute eligibility from live files, not this snapshot.

Saved evidence: `map_batches/campaign-review-20261127-target14197-*.json`, exact ZIPs under `mapping_backups/`, and `audits/map_vision_pilot/target14197/integrity-report.json`. `check_target14197.py` replays all **54** saves/corrections to both live documents and atomically refreshes `AI/verification-queue.json`; run `final-sanity.py` afterward to retain the extended report. All **488** pre-pass connection objects remain; the final graph has **1,579** connections. All **718** changed shared feature endpoints match their canonical opposite endpoint. Original artwork and reviewed sheet hashes match. Unknown fields/manual records are retained by exact full-document replay. Thirteen focused offscreen tests passed (`tests.test_map_review_status`, `audit_tools.test_context_review`, `audit_tools.test_verify_water_transport`), rerun outside sandbox after temporary fixture permission failures. Live GUI reload remains untested. Manual check: reload map review, inspect the final numbered Wadi targets 0700/1516/1925/0102 against their original artwork, and confirm both shared endpoints without saving stale editor state.

Corrections are part of the replay: narrow unticked route ambiguities and Log's conflicting saved gauge were reopened, Shilli was reopened because its printed digits are erased, grey rails were corrected to broad gauge on this pass's appended links, and the omitted border at Map 9 FB-SF 39,58 / 40,59 was paired. Do not replay original uncorrected observations in isolation. Specific unresolved reasons are indexed in `target14197/remaining-deferrals.json` (77 still-pending explicit deferrals); additional omitted complex panels are described in batch review notes. Mixed border widths require per-side adjudication; clipped numbers, seams, water/route combinations and conflicts with already verified neighbors stay pending.

CNN: no model weights or inference thresholds changed in this pass. `target14197/new-transport-labels.json` contains 4,868 distinct edges from 894 explicitly reviewed transport components, excluding five reopened approvals and applying saved corrections. The merged transport corpus has 20,476 distinct edges and zero conflicts. Training: 10,685 (590 crossings); Map 9 calibration: 4,053 (497 crossings); Maps 8/11 evaluation: 5,738 (714 crossings). Physical-edge and board-role guards passed; image duplicate/near-duplicate leakage screening is still required before fitting. See `training-label-report.json` and `AI/astra-transport-training-prompt.txt`. The prior experimental 369→126 false-alert / 24→25 miss result among 260 held-out crossings is historical; it is not a new measured gain from this pass. Keep prediction evidence separate from visual approval.

## Historical checkpoints below

Live snapshot refreshed at the continuation checkpoint on 2026-11-27. Of 34,302 unique playable hexes, **13,111 have all three components verified** and 21,191 still need at least one component reviewed. This is **+100 from the original 13,011 baseline**, including 89 completions in this continuation after the earlier 11. The lower pass target is 14,011: **900 more are required**; the 1,000 net-gain target is not yet met.

| Missing components | Hexes | Suggested review order |
| --- | ---: | --- |
| Transport only | 162 | Group by continuous railway, road, track or ferry. Review the shared crossing and both endpoints together. |
| Map details only | 140 | Group by settlements and ports, rivers, coasts and water features, borders or relief hexsides. |
| Map details and transport | 2,199 | Start with corridors where the same river or route appears in successive panels. |
| Terrain and map details | 3,310 | Start with geographic clusters and repeated terrain symbols. Inspect mixed coastal and inland-water cases separately. |
| Terrain, map details and transport | 15,380 | Work by board and region. Isolate complex seams, crossings and overprinted artwork as targeted queues. |

The ten `campaign-review-20261127-continuation-*` batch records contain the saved patches, source panels and exact backups. [Integrity report](../audits/map_vision_pilot/continuation-20261127-single/integrity-report.json) replays all ten saves through the live documents. Component totals are terrain 15,612, map details 13,273 and transport 16,561. All 65 original transport connections are preserved; 98 reviewed connections were appended. Shared wadi observations on neighboring hexes did not promote those neighbors' review statuses.

Prioritize the remaining one-component cases using the new `continuation-20261127-single`, `continuation-20261127-positive-details` and `continuation-20261127-positive-transport` panels. Source-specific deferrals are recorded with those panels and in the route/wadi plans. Several shared route edges meet an already verified neighboring empty status: resolve that conflict explicitly rather than adding a connection or reopening a manual approval. Enlarged Map 5 FB-PG 23,79 and 23,80 panels show side-touching lake dots where saved suggestions say Minor River; those values and unfinished statuses were preserved for a separate water-feature comparison. Printed border types, erased numbers, coastal route subtypes and mixed stony terrain remain pending. The fresh strict native palette/feature screen found only two additional clear candidates, both reviewed and saved; it did not authorize automatic approvals.

The 26 focused offscreen review/persistence checks passed after rerunning outside the sandbox because temporary fixture creation/cleanup was denied on the first run. Original artwork hashes, canonical unique playable keys, paired sides, retained crossing-label conflicts, exact recovery ZIPs and full-document plan replay were checked. Live GUI review remains untested. Manual checks: reload map review, inspect the track crossings at Map 6 FB-QH 9,5; the wadi sides at Map 12 FB-SE 6,66; the Miny point of interest at Map 5 FB-QG 30,96; and the three-way ferry branch in the positive-transport panel 9. Confirm saved statuses and both adjacent endpoints in the map UI.

[Verification queue](verification-queue.json) assigns every pending canonical key to exactly one group and board region. Each coordinate pair is the internal column and row. The SHA-256 digest identifies the saved terrain snapshot. Recompute the groups from the live campaign before resuming if that digest has changed.

Group nearby candidates into continuous feature runs once the source artwork supports the connection. Keep shared edges in a single work item with their two adjacent keys where possible. Record the source panels and defer crossings, ambiguous patterns or obscured sides that cannot be read from the source. Use the terrain, map detail and transport checks independently. Count unique fully verified keys only after all three components are saved. Keep projection work and original map approvals in separate workflows.

Useful starting sources are the existing prepared panels in audits/map_vision_pilot and the source-referenced work under map_batches. Older candidate labels and CNN output can help find work. The original artwork and applicable legend are the review evidence.

## Maps 5 and 6 timed review checkpoint

The Maps 5 and 6 review added 20 fully verified playable hexes in four batches. The saved total is 13,131 of 34,302, with 880 left to reach 14,011. Component totals are 15,612 terrain, 13,283 map details and 16,571 transport. The final six approvals covered woods hexes where a neighboring name extends into the target without a printed settlement symbol or other target detail. Replaying all four batches reproduced both live map files and the queue was refreshed.

Keep the Map 5 FB-PG Smedasforsen pair (27,58 and 28,58) pending until the printed waterways are traced and mirrored on both endpoints. The Map 6 FB-SG 64,48 railway remains pending until its gauge style is confirmed against the legend. Solid and dashed boundary runs still require border classification and shared-side reconciliation.
