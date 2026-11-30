# Campaign hex verification backlog

## Resume on another computer

Pull the project before opening the map editor. Put the original eight board images back under `assets/maps/` with their existing filenames and restore `reference/charts/UICFB.pdf` by private transfer. Git carries the saved terrain and transport, the component queue, recent text review receipts, selected deferrals and candidate-model weights.

Run `.venv/Scripts/python.exe rapid_map_reviewer.py --blind-review` for a fresh visual review. Match the canonical key and the six sides against the original board and the UICFB terrain key on PDF page 4. Keep terrain, map detail and transport approvals separate. Leave ambiguous readings pending and check both ends of shared crossings. Start with the [current queue](verification-queue.json) and [unresolved cases from the last pass](../audits/map_vision_pilot/target17197/remaining-deferrals.json).

To generate a fresh native candidate scan or a Woods suggestions preview, run these commands from the repository root. Install NumPy in the existing `.venv` for the CNN preview. Choose fresh output filenames for later runs.

```powershell
New-Item -ItemType Directory -Force tmp | Out-Null
.venv/Scripts/python.exe -m audit_tools.campaign_review --output tmp/desktop-native.json
.venv/Scripts/python.exe -m audit_tools.preview_woods --queue tmp/desktop-native.json --model audits/map_vision_pilot/cnn-woods-20261126 --output tmp/desktop-woods.json
```

`--assisted-review` uses board-specific historical evidence. To retain that mode and exact historical replay, privately transfer `mapping_backups/` and the original review panels under `audits/map_vision_pilot/` with their folder structure. Older full review snapshots and generated pixel caches can also be transferred privately if needed for reproducing previous experiments. Review previews and model scores leave approval to the reviewer.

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
