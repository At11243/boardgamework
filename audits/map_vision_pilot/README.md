# Map vision pilot

## Multiclass land CNN

`audit_tools.terrain_cnn` compares native RGB patches, RGB with local contrast, and a variant with channels for the printed terrain colors. All variants predict seven single land-terrain classes and an `Other` class for mixed or unsupported artwork. Map 9 sets the confidence cutoffs. Maps 8 and 11 are withheld from training and cutoff selection. The visual examples are sampled for class coverage, so the resulting acceptance rate is not a campaign-wide estimate. Training and scoring leave map verification statuses alone.

The Woods run added visually reviewed examples from Maps 5 and 6 and included the earlier, fully inspected land-and-woods batch. On 284 examples from Maps 8 and 11, Woods recognition rose from 0 of 108 to 107 of 108. The updated CNN also called one mixed-terrain hex Woods. Requiring `plain_woods` to find distributed tree symbols on clear ground and reject competing paint kept 103 correct Woods calls and deferred the mixed-terrain error and four valid Woods calls. The model, training labels, comparison and verification audit are in `cnn-woods-20261126`.

Use `audit_tools.preview_woods --queue <current-queue> --model audits/map_vision_pilot/cnn-woods-20261126 --output <new-preview>` to scan the full campaign for Woods-only candidates. `--include-water-review` exports a separate list for visual review when water is visible near a crop. The preview leaves the map unchanged and requires the queue to match the terrain and transport files.

To reproduce the palette experiment, export the labeled crops once and train from the cache. The second command reads the crop archive without opening the map artwork or loading Qt. Use fresh output paths.

```powershell
$labels = 'audits/map_vision_pilot'
.venv/Scripts/python.exe -m audit_tools.terrain_cnn --labels "$labels/cnn_terrain_review_20261126.json" --labels "$labels/cnn_terrain_fresh_20261126.json" --export-crops tmp/land-cnn-crops.npz
.venv/Scripts/python.exe -m audit_tools.terrain_cnn --from-crops tmp/land-cnn-crops.npz --output tmp/land-cnn-palette --mode palette --epochs 14
```

To generate a read-only relief preview, pass the latest campaign review queue and the palette model directory to `audit_tools.preview_relief`. The preview requires a complete printed grid outline and checks for competing terrain paint, lake dots, water and river ink, and heavy hexside markings before comparing CNN and queue labels. It samples both sides of each shared edge for brown bands and repeated dark marks. It also checks for water at the six corners, where the edge strips stop. The reason totals can overlap because a crop can trigger several checks.

```powershell
.venv/Scripts/python.exe -m audit_tools.preview_relief --queue map_batches/campaign-review-20261126-relief-features.json --model audits/map_vision_pilot/cnn-relief-20261126 --output tmp/relief-preview.json
```

## Campaign review run

The campaign queue covers the playable, canonical hexes on all eight sheets. Terrain, remaining terrain-record details, and transport are counted separately. Transport proposals preserve disagreement and identify sides with unreadable artwork. A proposal has no authority to mark a component verified.

Run the following from the repository root with a fresh output folder. The transport pass writes one proposal file per sheet before assembling the full transport export. If interrupted, rerun the transport command with `--resume` and the same map and models.

```powershell
New-Item -ItemType Directory tmp/campaign_review
.venv/Scripts/python.exe -m audit_tools.campaign_review --output tmp/campaign_review/native.json
.venv/Scripts/python.exe -m audit_tools.campaign_transport --output tmp/campaign_review/transport --bundle tmp/aligned_pass/review_candidate --rail-detail tmp/transport_detail/type_model/cnn.npz tmp/symbol_rail_fix/capacity.npz
.venv/Scripts/python.exe -m audit_tools.campaign_review --native tmp/campaign_review/native.json --model tmp/campaign_review/transport/proposals.json --output tmp/campaign_review/proposals.json
```

In the Rapid Reviewer, use **Load Model Suggestions**, open the merged proposal file, select **Unfinished Terrain or Transport**, and scan a board. The campaign export puts unavailable artwork and hexes with review candidates first. **Verify Terrain Only** saves the land type and surface. **Verify Transport Only** saves the six reviewed sides. The main verify action is for a hex whose remaining fields have been reviewed.

The uniform land and plain water commands can preview previously validated automatic candidates using `verify_plain_land --all-boards --plan <path>` and `verify_water_transport --plan <path>`. The uniform inland transport check is stricter. It requires terrain already verified, complete neighboring artwork of the same uniform terrain, a thin regular grid, and clean vertices. It produces an inspection plan using `verify_plain_land_transport --plan <path>`. After inspecting that plan, the campaign merge can apply it with `--apply-land-transport <path> --backup <path>`, updating the queue to reflect the saved transport status. All plans are pinned to the saved terrain and transport files on which they were prepared.

`verify_open_water_terrain --plan <path>` checks the two printed water colors, the small area reserved for the hex number, and the artwork along the inside of all six sides. This allows a water hex beside land that is entirely in the neighboring hex. After inspection, pass `--apply-water-terrain <path> --backup <path>` to `campaign_review` with the current queue as `--native` and a new `--output`. Only the terrain component is verified. Transport and any remaining details stay in the review queue.

`verify_open_water_transport --queue <queue> --plan <path>` checks fully reviewed water records whose transport is still open and whose six sides have no model or native transport alerts. It checks both approaches to each side and all six vertices for ink outside the printed grid. Inspect the preview, then pass `--apply-open-water-transport <path> --backup <path>` to `campaign_review` with the current queue as `--native` and a new `--output`. The saved transport connections are preserved.

`verify_native_land --terrain Steppe|Hills --queue <queue> --plan <path>` independently checks the terrain against native grass or hill paint, surrounding ground colors, and hex number ink. After inspecting the preview, pass `--apply-native-land <path> --backup <path>` to `campaign_review` with the current queue as `--native` and a new `--output`. The run sets only the terrain component to Verified.

## Extended rail tie review

`--rail-tie-review` is an opt-in companion to `--rail-detail`. It extends the native edge strip 78 pixels on each approach, follows the ink, and checks for short crossbars. It adds a review reason only when the broad baseline favors road and the detailed model favors low-capacity rail. Absent tie evidence never becomes a road or empty-transport decision.

On the 24-side follow-up, the option deferred the Karaman road formerly suggested as rail and two correct low-capacity rail suggestions. The result was 10 correct rail suggestions, one correct road suggestion, 13 deferrals, and zero wrong type suggestions in that sample. The same sample informed the decision to gate only disputed low-capacity suggestions. Across the two earlier transport audits, the extended trace found ties on 44 of 76 rail sides and zero of 26 road/track sides. One of those road strips had insufficient ink evidence to run the detector. Tie absence remains weak evidence.

Manual review is available now. The 64 visually audited open-water candidates still have Verified terrain and unfinished transport against the current saved-map fingerprints. Those records are a bounded starting batch. The remaining plain-water candidates need their batch-apply path and audit scope established, while land records still depend on review of exact terrain, transport and artwork. The rail experiments write proposals only.

## Waterways and rail detail review

The Lakes suggestion now requires at least one compact blue mark with a filled interior. Thin blue fragments that trigger the model are sent to review as **No compact lake dots**, without assigning Waterways automatically. This caught the original Lushnja error and all six new Waterways false positives in `waterways_lake_challenge.json`, while retaining all eight genuine Lakes suggestions in that batch. The shape check also found at least one compact dot in all 68 consistently labeled Lakes examples in the existing pilot corpus. It is a supplement to the classifier and does not establish that every compact blue mark is a lake.

Optional `--rail-detail ROAD_RAIL_CNN CAPACITY_CNN` adds specific rail type suggestions and review reasons to proposal exports. It calls for review when broad-type models disagree on a road proposal, a road proposal follows a strong rail-colored stroke, or a low-capacity prediction conflicts with visible parallel marks. The capacity model stores the parallel-stroke cutoff learned with the training labels. The option never creates saved links or changes verification status.

On the prior development set the guard changed all five wrong rail type suggestions to review, retained 43 correct rail calls, and sent two more real roads to review. The independent 24-side follow-up is in `rail_detail_followup_labels.json`. Twelve of 15 rails received the correct subtype and three were deferred with or without the guard. Of eight roads/tracks, one was correctly suggested, six deferred, and one called broad-gauge low-capacity rail. The guard added one road deferral on this set. The remaining Karaman road has a continuous gray stroke similar to broad-gauge rail. Detecting the periodic rail ties along an extended route is a candidate for the next experiment.

To inspect these cases, generate proposals for Map 11 MN-OE (19, 35) and Map 9 FB-QF (5, 7) with the model files from the terrain and transport audits. The first should show **No compact lake dots** with the frozen terrain model. The second should show **Possible double rail stroke** on side 1 when rail detail is enabled.

## Frozen follow-up on new artwork

The three `frozen_followup_*_labels.json` files contain the audit labels. Model weights and thresholds were fixed before selecting the new examples. Terrain training excluded Maps 8 and 11. The transport sample uses new locations on several boards, including training boards, and is enriched for rails and tracks. It is not a map-wide coverage estimate.

- **Plain water.** No transport crossings appeared in a fresh 64-hex visual sample drawn from the 1,041 candidates. The sample used a minimum allocation on each candidate board and random selection for the balance, and excluded the earlier 36 inspected locations.
- **Terrain.** The two scored components were correct together on all 46 paired crops, including eight with Lakes. Across all 64 lake decisions, the model found all 15 true Lakes symbols and called one Waterways hex Lakes. The evaluation is limited to the scored components.
- **Known rail crossings.** Combining the frozen capacity CNN, palette and parallel-stroke check gave 50 correct exact subtypes, one wrong and ten deferrals across 61 rail sides. The wrong call was a broad-gauge high-capacity crossing labeled low capacity.
- **Full transport path.** With the experimental broad-type CNN followed by rail subtype agreement, there were 43 correct exact rail subtypes, five wrong and 13 deferred. Thirteen of 18 roads/tracks received correct suggestions and five were deferred. Both ferries and all 11 absence controls were deferred. The full pipeline includes the existing crossing filter, lettering check and optional coastal, vertex and ferry review flags. The raw broad-type CNN alone identified 56/61 known rail sides and 18/18 roads/tracks. None of these audit results enabled automatic verification.

## Terrain components and low-capacity rail

`terrain_components_visual_batch.json` adds 168 visual component labels. This includes 11 plain-base labels, 57 Steppe labels, 12 Lakes labels and 88 no-lake labels. A plain base paired with Lakes means Lakes-only artwork in this experiment. It does not authorize saving a Clear and Lakes combination. Desert, Woods and Swamp examples are excluded from the binary base-texture fit, while lake symbols can still be scored independently on other substrates.

Refitting the original symbol centroids with the new labels left the scores unchanged on the new Map 9 and Map 11 crops. A six-pixel additional inset on the texture mask removed a border false positive on Map 11. The lake classifier retains the original crop. On held-out board folds, the original paired predictions matched both labels on 33 of 34 hexes, and the inset variant matched both on 34 of 34. This includes two Steppe-with-Lakes and one Lakes-only example. The inset was designed after inspecting the error and needs independent validation. These are component results and do not cover every terrain or feature in a complete saved record.

`low_capacity_rail_visual_labels.json` adds 40 labeled low-capacity edges, 24 standard gauge and 16 broad gauge. On the same 99 previously labeled examples using board-held-out evaluation, CNN low-capacity calls improved from 40/49 to 43/49 and high-capacity calls fell from 44/50 to 40/50. An experimental parallel-stroke measure, fitted with equal class weight on the training boards, combined with the ink palette to get 131 of 139 exact types. Requiring its capacity call to agree with the CNN kept 107 decisions, all correct on this sample. On the 99 previous examples it kept 75, all correct. The sample contains related rail corridors, and some examples were retrieved using similar stroke geometry. Run a fresh test on new routes before proposing automation. The classifier assumes a confirmed rail crossing. No classifier was promoted to the reviewer or used to edit saved data.

```powershell
$labels = 'audits/map_vision_pilot'
.venv/Scripts/python.exe -m audit_tools.terrain_component_audit --labels "$labels/terrain_components_visual_batch.json" --output tmp/terrain_component_metrics.json
.venv/Scripts/python.exe -m audit_tools.rail_subtypes --labels "$labels/rail_subtype_visual_labels.json" --labels "$labels/high_capacity_rail_visual_labels.json" --labels "$labels/low_capacity_rail_visual_labels.json" --output tmp/rail_balanced
```

## Ferry, road/rail, and rail capacity follow-up

`--ferry-review` adds a **Possible ferry** reason to proposal exports. It searches for dark dashed strokes with water flanking their approach. It flags the crossing for review without suggesting a transport type. On the labeled development examples it flagged 38 of 38 ferry sides and zero of 62 coastal controls. The Map 3 positives mostly share a route and the Map 11 (MN-OE 32, 50) side 3 example helped design the check. These counts do not establish board-wide recall. The whole-hex pilot now consults this check before accepting a sample hex as model-empty. The missed ferry moved out of the empty group, which fell from 64 to 63 of 160. The 1,041 plain-water candidates were unaffected.

`high_capacity_rail_visual_labels.json` adds 32 broad-gauge high-capacity sides. With whole boards held out, the original 67 sides improved from 54 to 56 correct capacity calls and from 52 to 55 exact subtype calls with the experimental palette check. On the original 18 high-capacity examples, capacity recall improved from 9 to 16. The original low-capacity examples lost five correct calls. On all 99 sides, capacity was correct on 84 and combined palette and capacity on 83.

The broad-type CNN trained on 181 road and rail labels, excluding Map 11. The 9×9 variant got 10 of 10 Map 11 rail sides and six of 11 roads/tracks correct. The prior deployed broad-type baseline got one of 10 rails and 10 of 11 roads/tracks. The comparison conditions on known crossings and reuses a development sample. The broad-type model remains experimental because of the road tradeoff.

Reproduce the rail training by passing both visual label files as separate `--labels` arguments to `audit_tools.rail_subtypes`. In the reviewer, load the export generated with `--ferry-review` and inspect Map 11 MN-OE (32, 50), side 3 for **Possible ferry**.

## Whole-hex preview and rail subtype pilot

`audit_tools.whole_hex_preview` produced 1,041 open-water candidates with terrain already marked Verified and transport unfinished. It requires a calibrated counterpart for each side, no saved connection involving the target, a plain-water interior, and clean water bands beside each gridline. A visual check of 36 initial candidates caught one thick border on Map 9 FB-SF (36, 66). The additional center-strip check removed that case and 17 other candidates. The other 35 visually inspected candidates remained in the tightened preview. This is a candidate count and no verification status was changed.

In an equal-size sample of 20 eligible saved hexes per board, the primary CNN and the continuity model agreed on empty transport for all six sides in both directions on 64 of 160 hexes. Eighteen of those 64 already had Verified terrain. The visual check found a missed ferry on Map 11 MN-OE (32, 50), printed 2914. The two-model agreement covers road and rail presence, and the ferry example rules it out for blanket empty-transport verification. The sampling fractions are descriptive because the eight boards have different populations.

`rail_subtype_visual_labels.json` covers 67 unique visually assigned rail sides checked against the UICFB Terrain Key, PDF page 4. Two experimental CNN heads classify gauge and capacity. On board-held-out folds they predicted gauge correctly on 37 sides, capacity on 54, and both on 30. The native ink palette separated black standard-gauge strokes from gray broad-gauge strokes on 65, with two deferrals. The palette work used this corpus for development. Combined with the held-out capacity predictions, it got 52 exact subtypes correct. It still needs a new audit, especially for broad-gauge high-capacity rail, which has only five labeled sides.

For an end-to-end component check, the existing broad transport-type model, given 21 known crossings on Map 11, called 10 of 11 roads or tracks correctly and one of 10 rail sides correctly. This checks broad type conditional on an actual crossing. The existing Map 8 Clear/Steppe experiment reproduced 17/24 for the CNN and 18/24 for the symbol baseline. The subtype pilot does not update either reviewer classifier.

```powershell
.venv/Scripts/python.exe -m audit_tools.whole_hex_preview --bundle tmp/aligned_pass/review_candidate --output tmp/whole_hex_preview.json
.venv/Scripts/python.exe -m audit_tools.rail_subtypes --labels audits/map_vision_pilot/rail_subtype_visual_labels.json --output tmp/rail_subtype_check
```

## Lettering-trained crossing review

`land_lettering_training.json` adds 39 visually labeled sides from Maps 5 and 9. `land_lettering_holdout.json` adds 36 new sides from Maps 8 and 11, which remained outside training. Retrieval favored dark print colors, including lettering near genuine road and rail marks. Both files label crossing presence, with ambiguous examples omitted.

On the new holdout, the primary CNN found 15 of 16 real crossings and made 15 false crossing calls on 20 negative sides. The CNN retrained with the 39 extra labels found 14 of 16 real crossings and made seven false calls. Used as a replacement in the reviewer, it gave one real crossing a no-crossing suggestion. The opt-in `--lettering-cnn` uses it only to defer existing positive suggestions. The reviewer displays **Lettering model disagrees** and leaves the absence decisions alone.

| Full proposal comparison | False crossings before → after | Correct crossings before → after |
| --- | ---: | ---: |
| Lettering holdout, 36 sides | 5 → 3 | 13 → 13 |
| Coastal follow-up, 62 sides | 3 → 1 | 43 → 42 |
| Previous alignment challenge, 70 sides | 0 → 0 | 43 → 43 |

The extra coastal deferral was a real crossing. The lettering model is an experimental second opinion. None of these targeted sets establish map-wide error rates. Build its weights with the same 9×9, opposite-average recipe used for the review candidate, adding a second `--training-labels audits/map_vision_pilot/land_lettering_training.json` and using `--challenge-labels audits/map_vision_pilot/land_lettering_holdout.json`. Pass the retrained weights to `--lettering-cnn` and keep the primary bundle's weights in `--crossing-cnn`. Map 8 FB-QF (18, 99), side 1 is a reproducible **Lettering model disagrees** example.

## Frozen coastal flag follow-up

`coastal_review_holdout.json` adds 62 visually reviewed edges from new locations on Maps 5, 8, 11 and 12. The batch enriches for possible water-artwork flags, road and rail crossings near water, and dark land ink. Map 8 and Map 11 were outside CNN training. Maps 5 and 12 supply fresh locations on training boards. The model, margin cutoffs and coastal rule were frozen before labeling. The label file records crossing presence only.

| Outcome on the 62 labeled edges | Coastal flag off | Coastal flag on |
| --- | ---: | ---: |
| Correct crossing suggestions | 43 | 43 |
| False crossing suggestions | 4 | 3 |
| Correct absence suggestions | 10 | 10 |
| Missed crossings labeled absent | 0 | 0 |
| Deferred | 5 | 6 |

The only changed suggestion was Map 5 BK-TH (68, 11), side 5. The coastline and adjoining dark artwork resembled a crossing. The coastal flag moved it to **Possible water artwork**. The three remaining false crossing suggestions involved lettering in land or shoreline crops. One real crossing stayed deferred for model disagreement in both runs. There were no changes on the two boards held out from CNN training. This supports keeping the flag available as an opt-in review aid. The single changed edge is too little evidence to make it a default.

To reproduce, export the unique keys from the label file and run the same review bundle twice with `--vertex-review`, adding `--coastal-review` to the second run. Use separate fresh output directories. Compare only the labeled sides. The Map 5 edge above should have a crossing suggestion in the first export and a review reason in the second.

## Coastal artwork and near-vertex checks

`coastal_vertex_challenge.json` contains 53 visually reviewed edges from previously unsampled neighborhoods on Maps 8 and 11. The batch is enriched for coastal artwork and strong or borderline vertex evidence. It omits ambiguous ferry-like marks and measures crossing presence only.

With the previously fixed vertex review threshold, four agreed absence suggestions moved to review. Three were real crossings and one had no crossing. Eleven of the 25 actual crossings in the vertex subset were below the vertex threshold. Most of those were already recognized by the crossing models. One crossing in the full challenge still received a no-crossing suggestion.

The optional `--coastal-review` check compares the dark stroke with the water immediately on its flanks. It requires at least one mostly open-water approach and little evidence for a crossing supported by land on both sides. The first version also deferred two real river crossings. Adding the open-water requirement kept those two crossing suggestions and still changed the known Cyclades lettering error to **Possible water artwork**. This refinement used the challenge observations. A fresh coastal holdout is needed before enabling the option more broadly. Two separate false crossing suggestions on the challenge were lettering on land.

Run `audit_tools.map_vision_pilot propose` with the existing review bundle, `--crossing-cnn`, `--vertex-review`, and `--coastal-review` to reproduce the review behavior. In the rapid reviewer, Map 11 MN-PE internal grid (41, 52), side 5 should display **Possible water artwork**. The option only defers suggestions.

## Alignment and reviewer dry run

The alignment CNN adds a second branch that samples pairs of 5×5 patches on opposite approaches at three angles and three distances from the edge. The paired version filters the two patches jointly. The matched version uses the same filter on each approach and pools the weaker response, so both approaches contribute. A separate option averages each native strip from both hex directions, with left/right reflection in each direction. This gives the same CNN prediction when the same strip is reversed.

The pass added 53 visually labeled training edges from Maps 9 and 12 and 70 fresh challenge edges from Maps 8 and 11, including 21 roads or tracks. The challenge samples are outside training and margin selection, but were used to compare candidates. The two new files are `crossing_alignment_training.json` and `crossing_alignment_challenge.json`.

| Crossing presence | Prior 9×9 CNN | 9×9 with extra training and both directions | Matched CNN with extra training and both directions |
| --- | ---: | ---: | ---: |
| Map 8 existing set, correct | 85/91 | 86/91 | 86/91 |
| Map 11 coastal set, correct | 15/19 | 16/19 | 15/19 |
| Fresh challenge, correct | 63/70 | 66/70 | 66/70 |
| Fresh challenge, roads/tracks detected | 19/21 | 19/21 | 19/21 |
| Fresh challenge, false crossings | 2/21 | 1/21 | 1/21 |
| Fresh challenge, accepted wrong after agreement, margin and water checks | 2 | 1 | 1 |

The 2,050-parameter single 9×9 CNN is the reviewed candidate. It ties the 2,802-parameter matched CNN on the fresh set and performs better on the coastal set. The larger paired model without opposite averaging detected one more road on the fresh set, at the cost of more mistakes on the older Map 8 and coastal sets. The reliability margin is selected using the original Map 11 development labels. An accepted absence still missed a road near a vertex. **Possible crossing near vertex** is an opt-in review flag for accepted absences with strong line evidence near the endpoint. This flag was added after seeing the missed road, so that case is a development check.

The 320-hex Map 11 dry run with the optional flag generated 165 crossing suggestions, 1,550 no-crossing suggestions, and 153 deferred sides. A native-art spot check found real crossings in 21 of 22 crossing suggestions. All four vertex flags showed crossings, including the known missed road and three newly inspected sides. Eleven targeted absence suggestions were also checked and matched the artwork. See `map11_alignment_pilot_labels.json` for the sampled sides. These are review suggestions and the spot check is too small for automatic verification.

Build a bundle and generate a review proposal from the project root. Use a fresh output directory. `--pilot-models` preserves the existing lake and transport-type pilots, pairs the selected CNN with the benchmarked crossing baseline, and binds the model and margin settings with a checksum.

```powershell
$bundle = 'tmp/crossing_review_candidate'
$labels = 'audits/map_vision_pilot'
.venv/Scripts/python.exe -m audit_tools.evaluate_overlay_training --task transport --kernel-size 9 --average-opposite --training-labels "$labels/crossing_alignment_training.json" --challenge-labels "$labels/crossing_alignment_challenge.json" --coastal-labels "$labels/coastal_map11_labels.json" --pilot-models tmp/map_vision_next/models.json --output $bundle
.venv/Scripts/python.exe -m audit_tools.map_vision_pilot unfinished --board 'Map 11' --output $bundle
.venv/Scripts/python.exe -m audit_tools.map_vision_pilot propose --output $bundle --targets "$bundle/targets.json" --crossing-cnn "$bundle/transport.npz" --vertex-review
```

Load the resulting `proposals.json` with **Load Model Suggestions** in the rapid reviewer. Map 11, FB-QE internal grid (20, 90), side 5 should display **Possible crossing near vertex** when the flag is enabled. Add `--matched` or `--aligned` in place of `--kernel-size 9` to reproduce the experimental architectures. The CNN detects crossing presence. The existing pilot still suggests the broad transport type when a crossing passes the checks.

## Crossing architecture comparison

The two-branch CNN combines 5×5 filters sampled at every pixel in the central 25 rows with 9×9 filters sampled every other pixel over the full 49-row strip. Each branch uses eight filters and mean pooling in six regions. The classifier learns from both pooled outputs together. The capacity comparison uses 16 filters in the single full-strip branch.

All variants use the same 224 augmented-corpus training edges before reflection. Map 8 and Map 11 remain outside training, with the existing Map 11 development examples used to select cutoffs separately from the 19 coastal evaluation edges. This reuses previously examined holdouts.

| Result | Single 9×9, 8 filters | Two branches | Single 9×9, 16 filters |
| --- | ---: | ---: | ---: |
| Parameters | 2,050 | 2,754 | 4,098 |
| Map 8 false crossings | 5/54 | 5/54 | 5/54 |
| Map 8 rail crossings detected | 32/32 | 30/32 | 32/32 |
| Map 8 road/track crossings detected | 3/4 | 3/4 | 3/4 |
| Map 8 agreements accepted after water deferral | 77/91 | 48/91 | 77/91 |
| Map 11 coastal false crossings | 4/12 | 3/12 | 7/12 |
| Map 11 coastal crossings detected | 7/7 | 7/7 | 7/7 |

The single 9×9 branch with eight filters remains the preferred CNN candidate. The two-branch version's one fewer coastal false positive did not improve the coastal agreement gate and came with lower Map 8 rail recall and coverage. The 16-filter run matched the small model on Map 8 and produced more false coastal crossings. Each model accepted seven correct decisions after the coastal agreement and water checks. The experimental artifacts can be loaded by the agreement evaluator. To verify a candidate, rerun with a fresh output directory and inspect the per-edge results in `transport_metrics.json`.

```powershell
.venv/Scripts/python.exe -m audit_tools.evaluate_overlay_training --task transport --multiscale --coastal-labels audits/map_vision_pilot/coastal_map11_labels.json --output tmp/crossing_multiscale
.venv/Scripts/python.exe -m audit_tools.evaluate_overlay_training --task transport --kernel-size 9 --filters 16 --coastal-labels audits/map_vision_pilot/coastal_map11_labels.json --output tmp/crossing_16_filters
```

## Coastal review and wider crossing CNN

New proposal exports mark a predicted crossing for inspection when more than one-third of the pixels in each approach match the open-water color. The rapid reviewer shows **Water on both sides** beside that side and in its transport tooltip. To check the UI, regenerate a proposal file and load it with **Load Model Suggestions**. Map 8, BK-SH grid (1, 4), side 4 is a reproducible lettering example.

The crossing experiment widened the native filters from 5×5 to 9×9 while keeping the eight filters, stride, and pooling layout. Both versions trained on the same labels. The parameter count rose from 706 to 2,050.

| Holdout result | 5×5 | 9×9 |
| --- | ---: | ---: |
| Map 8 false crossings among 54 negative sides | 10 | 5 |
| Map 8 rail crossings detected | 32/32 | 32/32 |
| Map 8 road/track crossings detected | 2/4 | 3/4 |
| Map 11 coastal false crossings among 12 negative sides | 6 | 4 |
| Map 11 coastal crossings detected | 7/7 | 7/7 |

The Map 11 coastal labels are disjoint from the examples used to select agreement margins. They include 19 visually reviewed sides and are deliberately enriched for coastal artwork. Adding the water check after model agreement deferred three false crossing predictions for the 5×5 CNN and one for the 9×9 CNN. It also deferred three real crossings for each model. The check is appropriate for routing ambiguous edges to review. The CNN remains experimental.

The new texture batch adds five visually confirmed Clear and 33 Steppe examples from Maps 6, 9 and 12. With these labels the experimental CNN scored 17/24 on Map 8, up from 7/24 with the previous additions. The symbol-feature baseline scored 18/24. There are still only nine Clear training examples.

Reproduce the crossing comparisons with a fresh output path for each kernel width.

```powershell
.venv/Scripts/python.exe -m audit_tools.evaluate_overlay_training --task transport --kernel-size 5 --coastal-labels audits/map_vision_pilot/coastal_map11_labels.json --output tmp/coast_5
.venv/Scripts/python.exe -m audit_tools.evaluate_overlay_training --task transport --kernel-size 9 --coastal-labels audits/map_vision_pilot/coastal_map11_labels.json --output tmp/coast_9
.venv/Scripts/python.exe -m audit_tools.evaluate_overlay_training --task texture --output tmp/texture_native
```

## Superhex and lettering training

`overlay_visual_batch.json` adds 171 visually labeled observations across Maps 2, 5, 6, 8, and 9. The batch includes 130 transport edges, 29 lake-symbol negatives, and 12 Clear/Steppe observations. Nearby edges can share printed artwork. These targeted observations do not estimate overall map accuracy.

Run `.venv/Scripts/python.exe -m audit_tools.evaluate_overlay_training --output tmp/overlay_benchmark` with a fresh output directory. The benchmark fits both versions on the same boards, saves the experimental models and per-example reports, and compares the models on Map 8. It reserves Map 11 to choose an agreement margin where enough examples are available. The published agreement cutoffs are exploratory and never write to the map.

On Map 8, the crossing CNN reduced false alarms from 13 to 10 among 54 negative edges. It found all 32 rail crossings in both runs, while road/track recall fell from three of four to two of four. The nearest-neighbor baseline produced five false alarms. The agreement gate accepted 75 of 91 decisions, including three false positives from sea lettering. A post hoc check deferring crossing proposals with more than one-third exact water color on each outer half of the strip caught all three and deferred none of the correctly accepted crossings in this sample. Evaluate this check on fresh boards before using it for automatic decisions.

For lake dots, the added training labels removed one false positive and introduced one missed lake on 30 examples. Both CNNs rejected all seven new graphic and lettering negatives. The original models remain the reviewer defaults.

For Clear versus Steppe, the augmented CNN called all 24 Map 8 examples Clear, missing all 17 Steppe hexes. The original CNN scored 15/24 and the symbol-feature centroid scored 18/24. Training included only four Clear examples, and Map 11 had no labels for this decision. Collect comparable Clear and Steppe backgrounds before revisiting the CNN.

## Agreement review

`agreement_map9_labels.json` records a fresh Map 9 sample with no exact overlap with the previous Map 9 spot check. Map 9 was outside the training boards for the six models compared, though the board was inspected previously. Terrain samples mix random and lake-enriched retrieval. `agreement_training_labels.json` adds 31 separately reviewed Map 11 examples for later training.

Run `.venv/Scripts/python.exe -m audit_tools.model_agreement --labels audits/map_vision_pilot/agreement_map9_labels.json --baseline tmp/map_vision_next/models.json --lakes tmp/terrain_cnn_penalty/cnn.npz --crossing tmp/crossing_cnn_penalty/cnn.npz --type tmp/transport_cnn_contrast/cnn.npz --output tmp/agreement_map9_report.json` (use a new output filename if it exists). The report includes individual opinions, correct and wrong agreements, and agreements by visually reviewed class.

| Decision | Correct agreements | Wrong agreements | Disagreements |
| --- | ---: | ---: | ---: |
| Lakes | 10 | 0 | 10 |
| Crossing presence | 38 | 0 | 3 |
| Crossing and type together | 36 | 0 | 5 |

Of the 36 joint transport agreements, 34 were no-crossing and two were road/track. Both reviewed railway edges went to disagreement. These development results justify a review queue experiment. Automatic verification remains off.

The pilot learns three decisions from native map artwork. It suggests the Lakes terrain symbol, a road or rail crossing at a hexside, and broad transport type for a proposed crossing. It can export a review batch without changing terrain, transport, or Verified statuses.

The visual answers in `visual_labels.json` were transcribed from the crops using the Terrain Key, UICFB PDF p4. Existing map entries helped retrieve crops. The labels are keyed by board, region, grid coordinates, and hexside where applicable. Blank or doubtful examples can be excluded. A crossing without a defensible type is labeled Crossing.

| Development comparison | Correctly detected | Mistakes |
|---|---|---|
| Lake dots on Map 8, training on Maps 5 and 6 | 7 of 7 lake crops | 1 false positive among 16 other crops |
| Transport crossing, board held out in turn | 44 of 53 crossings | 9 false positives among 47 edges |
| Rapid reviewer on the same transport examples | 11 of 53 crossings | 3 false positives among 47 edges |
| Transport type on visually confirmed, typed crossings | 20 of 22 road/track and 15 of 23 rail | 10 type errors |

The Map 8 lake batch combines 11 random candidates with 12 candidates enriched for water-colored marks. The transport set was curated around known corridors and visible lines. Its metrics come from board-held-out development comparisons. Crop selection and inspection informed feature development, and the transport type figures are conditional on a known crossing. Use the results to plan review effort, with particular attention to roads and rails close to a hex vertex, ambiguous line symbols, and board joins.

A separate six-hex Map 9 spot check used proposals generated before visual answers were entered. The model found all five visible rail crossings and correctly identified four as rail. It proposed crossings on two of 30 visually negative edges. One ambiguous edge was skipped. All six hexes lacked the Lakes symbol. The answers and results are in `map9_spot_check.json`.

## Reproduce

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
$pilot = 'tmp/map_vision_check'
$labels = 'audits/map_vision_pilot/visual_labels.json'
$edgeSeeds = 'audits/map_vision_pilot/edge_seeds.json'
.venv/Scripts/python.exe -m audit_tools.map_vision_pilot prepare --output $pilot --lake-holdout-board 'Map 8' --edge-seeds $edgeSeeds
.venv/Scripts/python.exe -m audit_tools.map_vision_pilot score --output $pilot --labels $labels
.venv/Scripts/python.exe -m audit_tools.map_vision_pilot fit --output $pilot --labels $labels
.venv/Scripts/python.exe -m audit_tools.map_vision_pilot propose --output $pilot --targets $edgeSeeds
```

`prepare` writes contact sheets and a review manifest. `fit` saves the fitted centroids and feature scales. `propose` accepts a JSON list of calibrated hex keys and outputs review suggestions for those hexes and their visible edges. Pass the same list to `prepare --targets` in a fresh output directory to generate blank review sheets for a new area. Distance margins measure differences between model distances. A manual review is still needed for type, terrain combinations, and matching the opposing edge at real map joins. Use a fresh output directory for another run so review files and proposals remain intact.

The optional `propose --texture-files` takes the existing frozen symbol model and rejection gate, in that order. These produce a separate Clear, Steppe, or Swamp suggestion when the gate accepts the crop. The lake and texture suggestions remain independent so a reviewer can keep both valid terrain components.

## Reviewing unfinished map entries

Open `rapid_map_reviewer.py` and select **Unfinished Terrain or Transport (Includes Water)**. Scan the board and use **Load Model Suggestions** to load a pilot `proposals.json`. The single-hex editor shows the candidate crossing sides and broad types beside the artwork. **Use Lakes Suggestion** stages that terrain choice. Confirm the exact road or railway subtype in the side controls before saving. An existing verified terrain or transport component is read-only in this queue. Saving advances to the next unfinished entry.

`unfinished --board 'Map 5' --output <directory>` exports eligible saved keys for a board. Use that `targets.json` with `propose` after fitting the model in the same directory. Board scanning also queues unmapped playable hexes when it can read the artwork.

The updated crossing model uses distance-weighted five-nearest-neighbor voting over 18 line-continuity measurements. It stores 100 labeled feature vectors and 18 feature scales. On the same board-held-out development sample it found 44 of 53 crossings, with 5 false positives among 47 negative edges, compared with 9 for the earlier centroid model. Lake and road-versus-rail subtype decisions still use the standardized nearest-centroid models above.

## Transport CNN experiment

### CNN refinement pass

Added 62 visual training labels from candidate-rich Map 5 hexes (54 transport, eight terrain) and a separate enriched Map 9 development batch (53 transport, nine terrain). Reflected samples are added only after splitting by board, and fitted artifacts record their training boards. Peak pooling augments averages with individual strong responses to preserve tiny marks. The agreement tool can average original and reflected logits and show what happens at several exploratory logit margins.

- **Lakes:** the reflected peak/mean variant scored 23/23 on Map 8, compared with 21/23 for the same enlarged corpus and mean pooling without reflection, and 22/23 for the centroid. The enriched Map 9 terrain subset is all negative, so its 9/9 result only measures false alarms in that subset.
- **Crossing:** the reflected mean-pooling variant scored 51/54 on Map 11 (all eight positive edges and three false positives), compared with 48/54 without reflection. On the enriched Map 9 batch, the expanded model with reflection averaging scored 46/53 versus 40/53 for the earlier CNN and 47/53 for the current baseline.
- **Crossing normalization check:** reflected mean pooling matched 28/28 Map 12 edges for both row-wide and sliding-window contrast (three positive edges). Sliding-window contrast yielded another wrong joint agreement on the enriched Map 9 batch, so it remains experimental.
- **Joint crossing and type:** peak/mean subtype pooling with the expanded crossing CNN scored 45/52 on the enriched Map 9 labels versus 37/52 previously and 44/52 for the current baseline. Joint agreement had 41 correct, zero wrong, and 11 disagreements. Crossing presence alone had three wrong agreements concentrated on one hex. The enriched sample and repeated development runs do not justify automatic verification.

Candidate artifacts are in `tmp/terrain_map8_peak_reflect`, `tmp/crossing_cnn_challenge`, and `tmp/type_cnn_challenge`. Use `--reflect` during training and `--average-reflections` in the agreement benchmark to reproduce orientation averaging. The reviewer still uses the existing models.

The next training batch added 28 visually labeled Map 12 edges and 17 lake-symbol examples across Maps 5, 6, and 12. Map 11 remained out of training for the transport check, and Map 8 remained out of training for the terrain check. With the larger training set, the crossing CNN scored 23/26 on Map 11 at the original loss weight and 24/26 with `--negative-weight 1.5`. The previous CNN scored 25/26. The expanded lake model scored 18/23 at the original loss weight and 19/23 with the added negative weight. On the latter run it made two false lake calls and missed two lake hexes. The existing lake classifier still scores 22/23. These repeated development comparisons use small fixed boards and are not a new blinded evaluation.

`--task crossing` trains the same architecture separately to detect the presence of any road or rail crossing. Across the original 100 board-held-out examples it scored 76/100 versus 86/100 for the current weighted nearest-neighbor crossing model. For the new Map 11 spot check, use `--task crossing --contrast --evaluation-labels audits/map_vision_pilot/map11_visual_labels.json --evaluation-board 'Map 11'` with a fresh output directory. The CNN scored 25/26 and the current model scored 24/26. Both missed one crossing. The CNN had no false crossing suggestions and the current model had one. The holdout comprises five hexes and remains separate from training. It is useful for checking the workflow and too small to establish a general performance advantage.

The contrast experiment adds row-local RGB normalization and a class-balanced loss. Run it with `--contrast --output tmp/transport_cnn_contrast`. It scored 31/45 on the same board-held-out examples. This is a development comparison after inspecting the original result. The hand-feature centroid baseline still scores 35/45.

`.venv/Scripts/python.exe -m audit_tools.transport_cnn --output tmp/transport_cnn` trains a 706-parameter NumPy CNN on the 45 visually labeled road/track and rail strips. It uses eight native 5×5 RGB filters, ReLU, spatial average pooling in a 2×3 grid, and a two-output linear head. The standard 35-epoch run scored 11/45 on board holdouts versus 35/45 for the centroid baseline. The CNN weights are experimental. The reviewer still uses the baseline. A larger, more balanced set of typed crossings across boards is the next useful training input.
