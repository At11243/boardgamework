# Campaign hex verification backlog

## Resume on another computer

Update the project before opening the map editor. Follow the [source artwork guide](../docs/source-artwork.md) for the eight calibrated board images under `assets/maps/`. Restore the original `reference/charts/UICFB.pdf` by private transfer before using its printed key to sign off visual reviews. Git carries the saved terrain and transport, the component queue, recent text review receipts, selected deferrals and candidate-model weights.

Run `.venv/Scripts/python.exe rapid_map_reviewer.py --blind-review` for a fresh visual review. Match the canonical key and the six sides against the original board and the UICFB terrain key on PDF page 4. Keep terrain, map detail and transport approvals separate. Leave ambiguous readings pending and check both ends of shared crossings. Start with the current queue and the unresolved cases from the latest pass. [Current queue](verification-queue.json) [Latest deferrals](../audits/map_vision_pilot/target29743/reciprocal-recheck-deferrals.json)

To generate a fresh native candidate scan or a Woods suggestions preview, run these commands from the repository root. Install NumPy in the existing `.venv` for the CNN preview. Choose fresh output filenames for later runs.

```powershell
New-Item -ItemType Directory -Force tmp | Out-Null
.venv/Scripts/python.exe -m audit_tools.campaign_review --output tmp/desktop-native.json
.venv/Scripts/python.exe -m audit_tools.preview_woods --queue tmp/desktop-native.json --model audits/map_vision_pilot/cnn-woods-20261126 --output tmp/desktop-woods.json
```

`--assisted-review` enables shared-edge evidence in the reviewer. To reproduce historical evidence and exact replays, privately transfer `mapping_backups/` and the original review panels under `audits/map_vision_pilot/` with their folder structure. Older full review snapshots and generated pixel caches can also be transferred privately if needed for reproducing previous experiments. Review previews and model scores leave approval to the reviewer.

## Current verification pass

The Danish and Norwegian shoreline review checked eight paired panels and completed Stavanger and the peninsula west of Fjerritslev. Four reciprocal transport crossings and one shared river face were recorded. The Öland ferry and road still share a face the editor models as a single transport type. The campaign has **29,685 of 34,302** whole. Exact replay, normal eight-board load and all 19 focused tests passed. A refreshed native scan excludes earlier reviewed and deferred candidates for the next shoreline group. [Shoreline batch](../map_batches/campaign-review-20261203-broad_water_baltic_and_balkan_tail_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-water-baltic-and-balkan-tail-1-smoke.json)

## Map 8 and 9 inland crossings

The Map 8 and 9 inland review read 24 paired panels. Voroshilovsk completed all components and eight shared detail faces were mirrored, including Belotint–Dobra fortifications, the Aksay branch and the Manych tributary. Protected omissions remain pending at the Volga and Poim. The campaign had **29,683 of 34,302** whole. Exact replay, normal eight-board load with 720 matched crossings and 16 updated hexside records, and all 19 focused tests passed. [Inland batch](../map_batches/campaign-review-20261203-broad_live_concordant_crossings_3.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-live-concordant-crossings-3-smoke.json)

## Northwestern shoreline review

The northwestern shoreline review compared 24 paired panels and completed eight whole hexes, including Aarhus, Härnösand, Haugesund, Olderfjord and Antipayuta. The Rabocheostrovsk track and two gray railway legs along Lake Höytiäinen were added on both endpoints. Preserved deferrals include the protected Kandalaksha Bay rail omission and the classification of the Den Helder fortress symbol. The campaign has **29,682 of 34,302** whole. Exact replay, normal eight-board load with 720 matched crossings and all 19 focused tests passed. The next 24 rendered paired panels compare printed route and waterway faces on Maps 8 and 9. [Northwestern shoreline batch](../map_batches/campaign-review-20261203-broad_water_northwestern_tail_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-water-northwestern-tail-1-smoke.json)

## Second agreeing-face review

The second agreeing-face review compared 24 paired panels and cleared two whole hexes. Seven shared river faces were mirrored, including the broad western reach at Atyrau and the narrow river west of Kumanovo. Protected reviews still hold several river grades, a weather overlay previously stored as a river, and eastern coastal restrictions. The campaign has **29,674 of 34,302** whole. Exact replay, normal eight-board load with 717 matched crossings and all 19 focused tests passed. Twenty-four new native shoreline panels are ready for the next pass. [Second agreeing-face batch](../map_batches/campaign-review-20261203-broad_concordant_details_2.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-concordant-details-2-smoke.json)

## First agreeing-face review

The first agreeing-face review compared 24 paired panels and cleared three whole hexes. Five narrow river faces were mirrored. Agreement in the saved data still requires visual confirmation: the western face of FB-PH:2210 shows separate lake dots, and the western face of FB-RF:0718 shows narrow irrigation markings. Both were previously recorded as Minor River and remain pending. The campaign has **29,672 of 34,302** whole. Exact replay, normal eight-board load with 717 matched crossings and all 19 focused tests passed. The next 24 agreeing-face candidates are rendered. [Agreeing-face batch](../map_batches/campaign-review-20261203-broad_concordant_details_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-concordant-details-1-smoke.json)

## Baltic, Finnish and Central European junctions

The Baltic, Finnish and Central European junction review checked 24 paired panels and cleared Örnsköldsvik, Gzhatsk and Schneidemuhl. Fifteen reciprocal routes and nine paired detail faces were added. The new details include Finnish full-lake faces, the eastern river at Gzhatsk, and three fortified border faces around Schneidemuhl. Protected prior route grades and omissions, and exact navigation and boundary details, remain pending. The campaign has **29,669 of 34,302** whole. Exact replay, normal eight-board load with 717 matched crossings and all 19 focused tests passed. The next review ranks candidates by existing reciprocal agreement and checks those faces against native artwork. [Junction batch](../map_batches/campaign-review-20261203-broad_side_strips_junctions_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-side-strips-junctions-1-smoke.json)

## Forest rail junctions and waterways

The forest rail junction and waterway review compared 24 paired panels and cleared four whole hexes, including Solnechnogorsk, Kattilstorp and Tingstade. Eight reciprocal routes and four paired waterway faces were added, including reaches of the Kallsjön, Kama and Dyoma. Borgholm's ferry and land road occupy the same face, which the rapid reviewer represents with a single route selection. The case stays pending. The campaign has **29,666 of 34,302** whole. Exact replay, normal eight-board load with 702 matched crossings and all 19 focused tests passed. Twenty-four western rail and shoreline junction panels are rendered for continued review. [Forest rail and waterway batch](../map_batches/campaign-review-20261203-broad_side_strips_forest_3.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-side-strips-forest-3-smoke.json)

## Second western forest review

The second western forest review compared 24 paired panels and cleared six whole hexes, including Spitsy, Hällefors, Burachikha and Tobolovo. Thirteen reciprocal routes and a narrow Moskva reach were added. The Tobolovo–Ishim railway raises fully verified first approaches to **487 of 616**. Exact pairings for certain older routes, separate railway and road links near Gällivare, and lake limits remain pending. The campaign has **29,662 of 34,302** whole, with **480** details-only and **333** transport-only. Exact replay, normal eight-board load with 694 matched crossings and all 19 focused tests passed. The next shortlist continues with native forest and railway comparisons. [Second western forest batch](../map_batches/campaign-review-20261203-broad_side_strips_west_tail_2.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-side-strips-west-tail-2-smoke.json)

## First western forest review

The western forest review compared 24 native panels and cleared five whole hexes, including Pomoroye, Kholuy, Yashur Bodya and Shumerlya. Thirteen reciprocal routes and four paired river faces were added. Protected earlier route omissions and grades, exact lake faces, and the navigation reach near Khimzha remain pending. The campaign has **29,656 of 34,302** whole, with **478** only awaiting details and **322** only awaiting transport. Exact replay, normal eight-board load with 681 matched crossings and all 19 focused tests passed. The next 24 western and central panels are rendered. [Western forest batch](../map_batches/campaign-review-20261203-broad_side_strips_west_tail_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-side-strips-west-tail-1-smoke.json)

## Central and southeastern rail and border review

The central and southeastern review compared 24 native panels and cleared five whole hexes, including Greifenberg, Sumy and Zhanaozen. Six reciprocal routes and seven paired detail faces were added, including fortified borders, one narrow Nitra reach and Iranian wadis. The Aral Sea classification, the second site beside Shahrud, and the terrain symbol north of Adilcevaz remain pending. The campaign has **29,651 of 34,302** whole. Exact replay, normal eight-board load with 668 matched crossings and all 19 focused tests passed. Twenty-four new western and central forest panels are rendered for the next review. [Central and southeastern batch](../map_batches/campaign-review-20261203-broad_side_strips_inland_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-side-strips-inland-1-smoke.json)

## Recent paired-neighbor review

The recent paired-neighbor review compared eight one-component panels. Larvik cleared transport after both printed railway branches were shown to share the saved northeast crossing. One narrow adjacent river face near Kunya was mirrored. Loutra's older road assignment, the opposing coastal transport near Jacobstad, and protected or uncertain boundaries at Lake Onega, Kemijoki and Irtysh remain pending. The campaign has **29,646 of 34,302** whole. Exact replay, normal eight-board load with 662 matched crossings and all 19 focused tests passed. The next shortlist covers fresh inland approaches on the central and southeastern boards. [Paired-neighbor batch](../map_batches/campaign-review-20261203-broad_paired_new_2.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-paired-new-2-smoke.json)

## Second native side-strip review

The second native side-strip review compared 24 panels and cleared five whole hexes, including Letnyaya, Tashly and Tolbazy. Six reciprocal crossings were added. Three freshly ranked transport-only cells still meet earlier approved omissions, including the outbound Ruhnu ferry. The campaign has **29,645 of 34,302** whole. Exact replay, normal eight-board load with 662 matched crossings and all 19 focused tests passed. The next panels focus on previously unreviewed one-component neighbors of newly saved crossings or mirrored sides, including Loutra, Larvik and Jacobstad. [Second native side-strip batch](../map_batches/campaign-review-20261203-broad_side_strips_2.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-side-strips-2-smoke.json)

## First native side-strip review

The native side-strip review compared 24 panels and cleared three whole hexes. It added four paired crossings and recorded printed site names, including Kadnikov, Malinnik and Peganovo. River reaches and protected opposite route omissions remain pending. The campaign has **29,640 of 34,302** whole, with **470** only awaiting details and **288** only awaiting transport. Exact replay, normal eight-board load with 656 matched crossings and all 19 focused tests passed. The next batch starts with three freshly ranked transport-only candidates and continues through the western and central board shortlist. [Native side-strip batch](../map_batches/campaign-review-20261203-broad_side_strips_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-side-strips-1-smoke.json)

## Second western Baltic and forest review

The second western Baltic and forest review checked 24 paired native panels. Four whole hexes cleared, and 13 reciprocal routes and two mirrored Archangel military-district boundaries were added. The protected ferry omissions and railway grades, and the Bornholm and Tobol shared faces, remain open. The campaign has **29,637 of 34,302** whole. Exact replay, normal eight-board load with 652 matched crossings and all 19 focused tests passed. The next review ranks native side strips to prioritize quieter surroundings for paired visual checks. [Second western and central batch](../map_batches/campaign-review-20261203-broad_low_ink_west_central_2.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-low-ink-west-central-2-smoke.json)

## First western Baltic and forest review

The western Baltic and forest review checked 24 paired native panels, completing six whole hexes, including the peninsula west of Bunge and the northern approaches to Tankavaara and Kostomuksha. Nine reciprocal crossings were added. Protected track omissions, the printed limit of navigation in the Penza area, and the full-lake faces in the Nokia and Sommen areas remain pending. The campaign has **29,633 of 34,302** whole. Exact replay, normal eight-board load with 639 matched crossings and all 19 focused tests passed. The next 24 western and central candidates are rendered. [Western and central batch](../map_batches/campaign-review-20261203-broad_low_ink_west_central_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-low-ink-west-central-1-smoke.json)

## Mediterranean coastal and Balkan approaches

The Mediterranean review checked 18 paired native panels. Aleppo cleared all three components, and the pass verified 18 terrain, nine map detail and four transport records, added 12 reciprocal crossings, and mirrored nine shared border faces. Protected ferry omissions, grades and the unresolved Stryama, Evros and Axios river details remain pending. The campaign has **29,627 of 34,302** whole. Exact replay, normal eight-board load with 630 matched crossings and all 19 focused tests passed. The next review compares a fresh shortlist of low-mark western and central forest panels. [Mediterranean batch](../map_batches/campaign-review-20261203-broad_mediterranean_routes_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-mediterranean-routes-1-smoke.json)

## Second Baltic, North Sea and Mediterranean coastal review

The second water-ranked coastal review checked 22 paired native panels. Seven whole hexes cleared, including Texel, Saamso and Lerwick. Eleven reciprocal routes were added and the southwest border at Milot was mirrored. The Road of Life classification, protected route omissions, and the right interpretation of paired printed sites beside Iskenderum remain pending. The campaign has **29,626 of 34,302** whole. Exact replay, normal eight-board load with 618 matched crossings and all 19 focused tests passed. The next prepared panels cover Mediterranean coastal and ferry approaches. [Second coastal batch](../map_batches/campaign-review-20261203-broad_water_candidates_2.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-water-candidates-2-smoke.json)

## Open water and port approaches

The open-water and port review checked 25 paired panels selected from native water texture. Eight whole hexes cleared, including three Spitzbergen island cells and the Berdyansk, Fort Shevchenko and Potamos port cells. Nine reciprocal crossings were added and both an offshore future boundary and an international boundary were mirrored. Local ice labels, coexisting salt and open water near Strikove, and prior protected routes remain pending. The campaign has **29,619 of 34,302** whole. Exact replay, normal eight-board load with 607 matched crossings and all 19 focused tests passed. The next 22 water-ranked panels are prepared for the same evidence check. [Open-water and port batch](../map_batches/campaign-review-20261203-broad_water_candidates_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-water-candidates-1-smoke.json)

## Sparse coastal and forest candidates

The sparse coastal and forest review used the native artwork’s density of dark printed marks to rank a 24-panel review queue. The ranking provided candidates and each approval followed a paired visual reading. Seven whole hexes cleared. Three reciprocal crossings and five shared faces were recorded, including two boundary faces at the Kemijoki, both narrow river arms east of Velike Luki and the northeast Irtysh face. The campaign has **29,611 of 34,302** whole. Exact replay, normal eight-board load with 598 matched crossings and all 19 focused tests passed. The next review ranks apparent water and shoreline cells for the same paired native checks. [Sparse shores batch](../map_batches/campaign-review-20261203-broad_sparse_shores_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-sparse-shores-1-smoke.json)

## One-component follow-up

The one-component follow-up screened 22 paired panels around recent transport and boundary changes. Stary Krym cleared transport after a calibrated pixel check placed the nearest road and rail outside its vertices. The second Moskva face at Alfimovo was mirrored. The other cases still need protected route, navigation, relief, full-lake or multiple-site decisions. The campaign has **29,604 of 34,302** whole. Exact replay, normal eight-board load with 595 matched crossings and all 19 focused tests passed. The next review screens native panels with sparse printed routes and features for fresh comparable candidates. [One-component follow-up](../map_batches/campaign-review-20261203-broad_paired_followup_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-paired-followup-1-smoke.json)

## Aksay, Iletsk and Lake Inder

The Aksay, Iletsk and Lake Inder review checked 15 paired native panels. Aksay cleared all three components. Three reciprocal crossings were added, and the western river boundary in the southern Urals was mirrored. Protected railway grades, incomplete older routes and exact river or frontier boundaries still hold other candidates. The campaign has **29,603 of 34,302** whole. Exact replay, normal eight-board load with 595 matched crossings and all 19 focused tests passed. The next review checks one-component neighbors where a recently saved reciprocal route or boundary may remove the last blocker. [Aksay and Iletsk batch](../map_batches/campaign-review-20261203-broad_aksay_iletsk_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-aksay-iletsk-1-smoke.json)

## Tobol, Ishim and Kartaly

The Tobol, Ishim and Kartaly review checked 13 paired native panels. The steppe railway approach north of Kartaly cleared all three components. Three reciprocal crossings were added, including the track between Novopavlovka and Kushmurun. The old Kartaly gauge, opposing rail omissions, full-lake sides and river navigation remain pending. The campaign has **29,602 of 34,302** whole. Exact replay, normal eight-board load with 592 matched crossings and all 19 focused tests passed. The next prepared panels continue through the Map 9 rail and steppe regions. [Tobol and Kartaly batch](../map_batches/campaign-review-20261203-broad_tobol_kartaly_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-tobol-kartaly-1-smoke.json)

## Lake Peipus and Narva

The Lake Peipus, Pskov and Narva review checked 13 paired native panels. It verified 13 terrain, four detail and one transport records, added four reciprocal crossings and mirrored seven boundary pairs. The Narva is explicitly printed parallel to the thick boundary at the recorded faces. Prior approvals and exact full-lake sides continue to hold the whole count at **29,601 of 34,302**. Sillamäe and Vaivara:KZ are distinct printed diamonds in the same canonical cell, and the existing single settlement field needs an agreed treatment. Exact replay, normal eight-board load with 589 matched crossings and all 19 focused tests passed. The next prepared review follows the Map 6 interior. [Peipus and Narva batch](../map_batches/campaign-review-20261203-broad_peipus_narva_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-peipus-narva-1-smoke.json)

## Estonian islands and Gulf of Riga

The Estonian islands, Pärnu Bay and Gulf of Riga review checked 18 paired native panels and completed four whole hexes. Six reciprocal routes were added, including the Haapsalu–Heltermaa and Lemsi–Pärnu Bay ferry legs. Protected crossing ratings and omissions, including the Ruhnu ferry and Viljandi railway, the Hiiumaa winter sea-ice label, and exact maritime or full-lake boundaries remain pending. The campaign has **29,601 of 34,302** whole. Exact replay, normal eight-board load with 585 matched crossings and all 19 focused tests passed. The next prepared panels follow the Baltic interior east of the islands. [Estonian islands batch](../map_batches/campaign-review-20261203-broad_estonia_riga_gulf_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-estonia-riga-gulf-1-smoke.json)

## Interior Anatolia, Lake Van and Batumi

The interior Anatolia, Lake Van and Batumi review checked 15 paired native panels and completed three whole hexes, including Erdemli and the offshore Batumi boundary. One reciprocal railway was added and the printed offshore international border was mirrored. The older railway ratings, full-lake faces, and the dark print on the mountainous hex north of Adilcevaz still need separate evidence. The campaign has **29,597 of 34,302** whole. Exact replay, normal eight-board load with 579 matched crossings and all 19 focused tests passed. The next review re-ranks pending Baltic and opening-road records, including those held by a single component. [Anatolia and Batumi batch](../map_batches/campaign-review-20261203-broad_anatolia_van_batumi_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-anatolia-van-batumi-1-smoke.json)

## Black Sea, Crimea and Caspian ports

The Black Sea, Crimea and Caspian port review checked 25 paired native panels and completed nine whole hexes, including Zonguldak, Alushta, Izberbash and Bandar-e-Pahlavî. Twelve reciprocal crossings were added and the river boundary at Yalta was mirrored. The chart supports a Large Port at Feodosiya and a General Port with shipbuilding C at Bandar-e-Pahlavî. Prior route omissions, local coastal cliffs and vertex placements remain pending. The opening approach tally is 486 of 615. The campaign has **29,594 of 34,302** whole. Exact replay, normal eight-board load with 578 matched crossings and all 19 focused tests passed. The next candidate review continues into the southern inland rail and road approaches. [Black Sea and Caspian ports batch](../map_batches/campaign-review-20261203-broad_black_caspian_ports_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-black-caspian-ports-1-smoke.json)

## Eastern Carpathian and Dniester

The eastern Carpathian, Dniester and western Black Sea review checked 17 paired native panels. Siret and Berezivka cleared all three components. Two reciprocal crossings were added and the river boundary near Sokal was mirrored. Existing protected gauge and route differences, fortifications, and the Prut and Crimea navigation details remain pending. The campaign has **29,585 of 34,302** whole. Exact replay, normal eight-board load with 566 matched crossings and all 19 focused tests passed. The next candidate review covers the southeast coastal and interior portions of Maps 11 and 12. [Carpathian and Dniester batch](../map_batches/campaign-review-20261203-broad_carpathian_dniester_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-carpathian-dniester-1-smoke.json)

## Upper Kama, Luza and Moscow–Smolensk

The Upper Kama, Luza and Moscow–Smolensk seam review checked 21 paired native panels. Six whole hexes cleared, including Ust-Chernaya, Mosalsk, Naro-Fominsk and Klimovsk. Fifteen reciprocal crossings were added, and the river boundaries at Safonovo and Alfimovo were mirrored. Prior classifications and approved omissions still affect the Tyomkino and Voronovo stretches, and the river navigation and Upper Kama district boundaries require further evidence. One opening approach cleared, bringing its tally to 485 of 614. The campaign has **29,583 of 34,302** whole. Exact replay, normal eight-board load with 564 matched crossings and all 19 focused tests passed. The next candidate review covers the Central European portion of Map 8. [Kama and Moscow seam batch](../map_batches/campaign-review-20261203-broad_kama_moscow_seam_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-kama-moscow-seam-1-smoke.json)

## Trondheim and Spitsbergen

The Trondheim and Spitsbergen review checked 22 paired native panels. Ten whole hexes cleared, including Verdalsoren, the Trondheim fjord shore and the Hornsund coast. Six reciprocal routes were added. The Polar Urals terrain spelling from an earlier batch was corrected to the supported Mountain value, and the app load check now verifies the supported terrain values for all affected records. Protected rail ratings, mountain relief and the exact international frontier remain pending where the native artwork exposes a conflict. The campaign has **29,577 of 34,302** whole. Exact replay, normal eight-board load with 549 matched crossings and all 19 focused tests passed. The next paired panels cover the Map 6 interior and the Map 8 northern seam. [Trondheim and Spitsbergen batch](../map_batches/campaign-review-20261203-broad_trondheim_spitsbergen_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-trondheim-spitsbergen-1-smoke.json)

## Danish straits, Göteborg and Rügen

The Danish straits, Göteborg and Rügen review checked 18 paired native panels. Six whole hexes cleared, including Korsor, Næstved and Vesterø, and six reciprocal road and railway links were added. Göteborg has a source-backed Large Port with base 3 and shipbuilding B. Protected rail and ferry omissions, including the Sassnitz ferry and the Rügen rail junction, and exact maritime boundaries remain pending. The campaign has **29,567 of 34,302** whole. Exact replay, normal eight-board load with 543 matched crossings and all 19 focused tests passed. The next prepared panels cover the Trondheim fjords, Norwegian border range, and remote coastal cells. [Danish straits batch](../map_batches/campaign-review-20261203-broad_danish_straits_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-danish-straits-1-smoke.json)

## Finnmark, Lapland, Norwegian Sea and Kara Gates

The Finnmark, Lapland, Norwegian Sea and Kara Gates review checked 18 paired native panels. Nine whole hexes cleared, including five Norwegian Sea cells and two Kara Sea transits. Seven reciprocal crossings and both faces of the Tana river side at Varangerbotn were added. Prior approved omissions, the Teriberka winter sea-ice boundary, and local navigation and relief remain pending. A new crossing increased the opening approach total to 484 of 614. The campaign has **29,561 of 34,302** whole. Exact replay, normal eight-board load with 537 matched crossings and all 19 focused tests passed. The next review re-ranks the remaining single-component targets against the current queue. [Far north batch](../map_batches/campaign-review-20261203-broad_far_north_seams_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-far-north-seams-1-smoke.json)

## Lipetsk, Voronezh and Moksha

The Lipetsk, Voronezh and Moksha review checked ten paired native panels. Three whole hexes cleared, including Potma, Pervomysk and Novovoronezh. Three reciprocal routes and six paired river edges were added. The Voronezh limit of navigation still requires local interpretation. The campaign has **29,552 of 34,302** whole. Exact replay, normal eight-board load with 530 matched crossings and all 19 focused tests passed. The next prepared native panels cover the far northern coast around Lapland and Kola. [Lipetsk and Moksha batch](../map_batches/campaign-review-20261203-broad_lipetsk_moksha_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-lipetsk-moksha-1-smoke.json)

## Ob and Kazym

The Ob and Kazym review checked 13 paired native panels and verified 13 terrain, five detail and one transport record. One reciprocal track crossing and three mirrored river sides were added. Prior opposing approvals and full-lake faces still prevent whole completion among these cases. The campaign has **29,549 of 34,302** whole. Exact replay, normal eight-board load with 528 matched crossings and all 19 focused tests passed. The next prepared native panels cover the Lipetsk and Moksha valleys. [Ob and Kazym batch](../map_batches/campaign-review-20261203-broad_ob_kazym_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-ob-kazym-1-smoke.json)

## Ivanovo, Vladimir and the upper Volga

The Ivanovo, Vladimir and upper Volga review checked 14 paired native panels. Five whole hexes cleared, six reciprocal routes were added, and the Volga side beside Rozhnovo was mirrored. Four drawn crossings were missing on previously approved source records and had pending opposing transport. Existing saved crossings and approved neighboring omissions were preserved. The campaign has **29,549 of 34,302** whole. Exact replay, normal eight-board load with 527 matched crossings and all 19 focused tests passed. The next prepared native panels cover the Ob and Kazym. [Ivanovo and Vladimir batch](../map_batches/campaign-review-20261203-broad_ivanovo_vladimir_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-ivanovo-vladimir-1-smoke.json)

## Lepel and the Lithuanian frontier

The Lepel and Lithuanian frontier review checked 12 paired native panels. Five whole hexes cleared, including the Krulevschizna, Glęboki, Lyntupy, Golynki and Molodaya targets. Six reciprocal railway or track crossings were added, and the Lyntupy fortification side was mirrored. The campaign has **29,544 of 34,302** whole. Exact replay, normal eight-board load with 521 matched crossings and all 19 focused tests passed. The next prepared native panels follow the Ivanovo and Vladimir railway junctions. [Lepel and Lithuania batch](../map_batches/campaign-review-20261203-broad_lepel_lithuania_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-lepel-lithuania-1-smoke.json)

## Upper Silesia and Łódź

The Upper Silesia and Łódź review checked ten paired native panels. Tarnowskie Góry cleared all components. Fourteen reciprocal routes were added, along with paired canals, rivers and printed fortifications. The campaign has **29,539 of 34,302** whole. Exact replay, the normal eight-board load with 515 matched crossings and all 19 focused tests passed. The next prepared native panels follow Lepel through the Lithuanian frontier. [Upper Silesia and Łódź batch](../map_batches/campaign-review-20261203-broad_silesia_lodz_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-silesia-lodz-1-smoke.json)

## Finnish inland lakes and Tampere

The Finnish inland lakes, Tampere and Lake Saimaa review checked 24 paired native panels. Three whole hexes cleared including Mynttila and Johannes, and 11 reciprocal railway crossings were added. Continuous full-lake faces and conflicts with earlier rail reviews remain pending. The campaign has **29,538 of 34,302** whole. Exact replay, the normal eight-board load with 501 matched crossings and all 19 focused tests passed. The next prepared native panels cover Upper Silesia and the Łódź railway approaches. [Finnish lakes batch](../map_batches/campaign-review-20261203-broad_finnish_lakes_2.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-finnish-lakes-2-smoke.json)

## Wadden Sea, Jade Bay and the Weser

The Wadden Sea, Jade Bay and Weser review checked 24 paired native panels. Seven whole hexes cleared, including Groningen, Delfzijl and Sneek. Six reciprocal rail crossings were added, and printed port detail was saved at Emden, Wilhelmshaven and Bremerhaven. Fortress classification, competing island labels and protected track or navigation fields remain pending. The campaign has **29,535 of 34,302** whole. Exact replay, the normal eight-board load with 490 matched crossings and all 19 focused tests passed. The next prepared panels cover the Finnish inland lakes and their railway junctions. [Wadden Sea batch](../map_batches/campaign-review-20261203-broad_wadden_sea_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-wadden-sea-1-smoke.json)

## Aras, Lake Urmia and the Black Sea

The Aras, Lake Urmia and Black Sea approach review checked seven paired native panels. Naqadeh and Dzhubga cleared all components. Two transport routes were added and the Aras frontier and a high-mountain side were mirrored. The campaign has **29,528 of 34,302** whole. Exact replay, the normal eight-board load with 484 matched crossings and all 19 focused tests passed. The next prepared panels cover the Wadden Sea, Oldenburg approaches and the German and Dutch coast. [Aras and Urmia batch](../map_batches/campaign-review-20261203-broad_urmia_black_sea_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-urmia-black-sea-1-smoke.json)

## Lower Danube and Bucharest approaches

The Lower Danube, Bucharest approaches and Razim Lagoon review checked 15 paired native panels. Thirteen reciprocal routes and 11 mirrored waterways were added. Outstanding navigation, district boundaries and protected rail ratings prevented whole approval in this group. The new Moreni–Ploesti rail crossing added one pending opening approach, bringing that tally to 484 of 613. The campaign has **29,526 of 34,302** whole. Exact replay, the normal eight-board load with 482 matched crossings and all 19 focused tests passed. The next prepared native panels cover the Armenia–Iran border and Black Sea approaches. [Lower Danube batch](../map_batches/campaign-review-20261203-broad_lower_danube_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-lower-danube-1-smoke.json)

## Cyclades and Dodecanese

The Cyclades and Dodecanese review checked 21 paired native panels. Eight whole hexes cleared, including Keros, Naoussa, Ormos Athinios, Mykonos, Milos and Livadia. Twelve reciprocal ferry crossings were added. Several branches remain pending where they touch a printed vertex or meet an opposing approved omission. The campaign has **29,526 of 34,302** whole. Exact replay, the normal eight-board load with 469 matched crossings and all 19 focused tests passed. The next prepared native panels cover the Lower Danube and rail approaches from Bucharest. [Cyclades batch](../map_batches/campaign-review-20261203-broad_cyclades_ferries_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-cyclades-ferries-1-smoke.json)

## Kama, Vyatka, middle Volga and Belaya

The Kama, Vyatka, middle Volga and Belaya review checked 16 paired native panels. Bugulma and the through railway west of Arsk cleared all three components. Four reciprocal transport crossings and 12 mirrored major-river sides were added. Earlier opposing route approvals, exact border markings and some navigability records remain pending. The campaign has **29,518 of 34,302** whole. Exact replay, the normal eight-board load with 457 matched crossings and all 19 focused tests passed. The next prepared native review follows the Cyclades ferry network from Keros and Paros across surrounding islands. [Volga and Kama batch](../map_batches/campaign-review-20261203-broad_volga_kama_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-volga-kama-1-smoke.json)

## Lake Mälaren and mainland Sweden

The Lake Mälaren and Swedish mainland review checked native panels from the 24-case inventory and changed 13 pending targets. Enköping and the wooded corridor near Gamleby cleared all three components. Three reciprocal rail crossings and one mirrored river side near Ludvika were added. Stockholm now has a source-backed Large Port with base 2 and shipbuilding B. Opposing approved rail omissions and older gauge differences remain pending. The campaign has **29,516 of 34,302** whole. Exact replay, the normal eight-board load with 453 matched crossings and all 19 focused tests passed. The eastern Orenburg and Samara seams have four remaining conflicting railway or track records. The next native review proceeds to the upper Pechora. [Mälaren batch](../map_batches/campaign-review-20261203-broad_malaren_mainland_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-malaren-mainland-1-smoke.json)

## Northern Urals and upper Pechora

The northern Urals and upper Pechora review checked 15 paired native panels. Fifteen terrain and two detail records were verified, including the swamp near Yaksha and the woods around Sosva. The Major River east of FB-RH:1501 was mirrored. Protected opposing routes, river sides and military district boundaries still block whole approval in this group. The campaign has **29,514 of 34,302** whole. Exact replay, the normal eight-board load with 450 matched crossings and all 19 focused tests passed. The mainland Sweden and Lake Mälaren panels are ready for the next review. [Northern Urals batch](../map_batches/campaign-review-20261203-broad_northern_urals_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-northern-urals-1-smoke.json)

## Hamburg, Wismar and Stettin Lagoon

The Hamburg, Wismar and Stettin Lagoon seam review checked 12 paired native panels. One lakes hex east of Neubrandenburg cleared all three components, 10 terrain records were verified and eight reciprocal rail crossings were added. The Hamburg Great Port has naval base 1 and shipbuilding C. The district boundary, estuary and unusual coastal track markings remain pending at several sites. The campaign has **29,514 of 34,302** whole. Exact replay, the normal eight-board load with 450 matched crossings, and all 19 focused tests passed. The next native review covers the northern Urals, upper Pechora and the Siberian military district edge. [Hamburg and Stettin batch](../map_batches/campaign-review-20261203-broad_hamburg_stettin_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-hamburg-stettin-1-smoke.json)

The Buxtehude General Port retains Unknown facilities pending a separate facilities marker. [Port evidence correction](../map_batches/campaign-review-20261203-broad_buxtehude_facilities.json)

## Oldenburg and Amsterdam

The Oldenburg, Bremen, Amsterdam and Leiden seam review checked 14 paired native panels. Oldenburg, Volendam and the swamp junction southwest of Stade cleared all three components. Thirteen reciprocal railway crossings and one mirrored Weser side were added. Amsterdam has a source-backed Large Port with base 1 and shipbuilding B. Conflicting protected connections and several urban channels remain pending. The campaign has **29,513 of 34,302** whole. Exact replay, the normal eight-board load with 442 matched crossings and all 19 focused tests passed. The next native review covers the Hamburg area and the adjoining stitched sheet edge. [Western seam batch](../map_batches/campaign-review-20261203-broad_western_seams_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-western-seams-1-smoke.json)

## Stalingrad and the lower Volga

The Stalingrad and lower Volga pass checked eight paired native panels. The salt-lake shore at FB-RF:1319 cleared all three components. One broad-gauge crossing and four reciprocal Major River sides were added. The Stalingrad and Volzhskiy Small Ports were updated against the printed chart. The campaign has **29,510 of 34,302** whole. Exact replay, the normal eight-board load with 429 matched crossings and all 19 focused tests passed. The next native review covers the western map seams around Oldenburg, Amsterdam and Leiden. [Lower Volga batch](../map_batches/campaign-review-20261203-broad_stalingrad_coast_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-stalingrad-coast-1-smoke.json)

## Åland and the Archipelago Sea

The Åland, Archipelago Sea and Swedish coast pass inspected 24 paired native reports. Fourteen hexes cleared all components and 10 reciprocal links were added. New port evidence includes Pargas, Kapellskär, Rauma and Kärdla. Prior approved transport or border conflicts remain in several cases including the westbound approaches to Åva and the southern boundary at Kökar. The campaign has **29,509 of 34,302** whole. Exact replay, 19 focused tests and the eight-board load with 428 matched links passed. The next cluster covers Stalingrad, Volzhskiy and the lower Volga. [Åland batch](../map_batches/campaign-review-20261203-broad_aland_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-aland-1-smoke.json)

## Eastern Caspian, Anatolia and the Sterlitamak seam

The eastern Caspian and Anatolian cluster added six whole from ten cases and four routes. The Chulpan and Sterlitamak seam review then added four whole from eight cases and four tracks, reaching **29,495 of 34,302**. Byte-exact replay, eight-board load and all 19 focused tests passed for both. [Caspian and Anatolian batch](../map_batches/campaign-review-20261203-broad_karagel_anatolia_1.json) [Chulpan and Sterlitamak batch](../map_batches/campaign-review-20261203-broad_sterlitamak_1.json)

## Dardanelles, Limnos and Bosporus

The two Dardanelles, Limnos and Bosporus groups reviewed 38 paired native cases and completed 13 whole hexes. The saved records include the Istanbul Great Port with base 1 and shipbuilding C and the Üsküdar Large Port. Seven Bosporus routes and 17 Dardanelles and inland routes were added. Complex strait routes and several older mismatched types remain pending. The campaign reached **29,485 of 34,302** whole. Exact replay, normal eight-board load with 410 matched crossings and 19 focused tests passed. Next is the Caspian coast and Anatolian railway cluster. [Dardanelles batch](../map_batches/campaign-review-20261203-broad_dardanelles_1.json) [Bosporus batch](../map_batches/campaign-review-20261203-broad_bosporus_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-bosporus-1-smoke.json)

## Narvik and mainland Norway

The Narvik and mainland Norway review inspected 15 paired native cases. Karlsøya, Bogen and Vidrek cleared all three components. Seven reciprocal links were added. Narvik has source-backed Small Port, naval base 3, shipbuilding D and anchorage fields plus its east railway. Its border and protected western transport remain pending. The campaign has **29,472 of 34,302** whole. Exact replay, the eight-board load with 386 matched links and all 19 focused tests passed. Next are native Gallipoli, Limnos and Marmara panels. [Norway batch](../map_batches/campaign-review-20261203-broad_narvik_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-narvik-1-smoke.json)

## Pechora Bay and Barents Sea

The Pechora Bay and Barents Sea continuation checked 12 paired panels and verified all 12 across their two remaining components. Saved transport already covered the group. The campaign reached **29,469 of 34,302** whole. Exact replay, eight-board load and 19 focused tests passed. [Pechora Bay batch](../map_batches/campaign-review-20261203-broad_pechora_shore_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-pechora-shore-1-smoke.json)

## Novaya Zemlya and Svalbard continuation

The Novaya Zemlya and Svalbard continuation inspected 47 paired native cases across two batches and completed all 47. The Krasino and Belushya Guba Small Port records were verified, along with the Khodovarikha point. Coastal and inland landforms were checked separately from the weather and sea-zone stripes. The campaign has **29,457 of 34,302** whole. Exact replay and all 19 focused tests passed. The normal eight-board load matched 379 cumulative crossings. Next are fresh Pechora and Kara shore panels and the mainland Norway cluster around Narvik. [Novaya Zemlya batch](../map_batches/campaign-review-20261203-broad_novaya_1.json) [Arctic continuation](../map_batches/campaign-review-20261203-broad_arctic_2.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-arctic-2-smoke.json)

## Svalbard first coastal cluster

The Svalbard review checked 24 paired native cases and verified all 24 across their remaining terrain and map-detail components. Native views distinguish the exposed shore, glacier and flat offshore water across the fjord and strait boundaries. Saved transport already covered those hexes. The campaign has **29,410 of 34,302** whole. Exact replay and all 19 focused tests passed. The normal eight-board load matched 379 cumulative crossings. The next native cases cover Novaya Zemlya and Khodovarikha. [Svalbard batch](../map_batches/campaign-review-20261203-broad_svalbard_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-svalbard-1-smoke.json)

## Terek and the western Caspian

The Terek and western Caspian review checked eight paired native cases and completed six whole. It added two reciprocal tracks through Stepnoye. Earlier opposing approvals kept two route conflicts open at Kalinovka and Vedeno. Exact replay, the normal eight-board load and all 19 focused tests passed at **29,386 of 34,302**. [Terek batch](../map_batches/campaign-review-20261203-broad_terek_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-terek-1-smoke.json)

## Patrai and Ionian Islands

The Patrai and Ionian Islands batch checked 17 paired native cases. Five hexes verified across all components, including Zakinthos, Agios Nikolaos and Argostolion. The batch added 11 reciprocal crossings and complete port details for Patrai and several island sites. The campaign has **29,380 of 34,302** whole. The eight-board load matched 377 cumulative crossings. Exact replay and all 19 focused tests passed. Rail routes previously saved as roads around Patrai and discontinuous ferry traces around Sami stay pending. Continue with the western Caspian and Terek basin native panels. [Ionian batch](../map_batches/campaign-review-20261203-broad_ionian_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-ionian-1-smoke.json)

## Turkish Black Sea coast

The Turkish Black Sea coastal batch checked 11 paired native cases. Carsibasi, Tirebolu, the Tirebolu inland road and Giresun cleared all three components. The campaign has **29,375 of 34,302** fully verified. Nine reciprocal crossings were added. The eight-board load matched 366 cumulative crossings. Exact replay and all 19 focused tests passed. Coastal cliffs near Rize and Pazar and the river faces at the Sincan rail junction remain pending. A 17-case Patrai and Ionian Islands continuation is underway. [Turkish coastal batch](../map_batches/campaign-review-20261203-broad_turkish_coast_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-turkish-coast-1-smoke.json)

## Attica, the Peloponnese and the western Aegean

The Attica, Peloponnese and western Aegean batch reviewed 24 paired native cases. Seven hexes fully cleared, including Lavrion, Kiato, Alivieri and Monemvasia. The batch added 13 reciprocal routes and partial port records at Piraeus, Athens, Khalkis and Kalamata. The lower numeral by the Athens port, the Corinth Canal detail and several cliffs remain pending. The campaign has **29,371 of 34,302** fully verified. Exact replay, 357 cumulative crossings in the normal eight-board load and all 19 focused tests passed. Next is the native Turkish Black Sea coastal corridor. [Aegean batch](../map_batches/campaign-review-20261203-broad_attica_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-attica-1-smoke.json)

## Ukhta, Vym and Pechora

The Ukhta, Vym and Pechora review verified 15 terrain records and added one reciprocal minor-river edge. Earlier opposing approvals blocked full details, so the whole count stayed at **29,364 of 34,302**. Exact replay, the eight-board load and all 19 focused tests passed. [Eastern Ural river batch](../map_batches/campaign-review-20261203-broad_ukhta_vym_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-ukhta-vym-1-smoke.json)

## Northeastern Caspian

The northeastern Caspian pass inspected nine paired native panels around Kulsary, Koschagyl and Tengiz. One open-water hex cleared all three components, and nine terrain and nine map detail records were verified. A single new reciprocal broad-gauge railway connection links Koschagyl and Kulsary. Protected opposing standard-gauge records leave eight transport reviews pending. The campaign has **29,364 of 34,302** fully verified. Exact replay, the eight-board load with 344 matched crossings and all 19 focused tests passed. Eastern Ural river seams and Central European fortification panels are queued for independent native detail checks. [Caspian batch](../map_batches/campaign-review-20261203-broad_kulsary_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-kulsary-1-smoke.json)

## Southwestern Norway

The southwestern Norway pass inspected 24 paired native panels and verified 24 terrain records, three details, three transport records and six reciprocal connections. The whole total remains **29,363 of 34,302**. The app matched 343 cumulative crossings, and byte-exact replay and all 19 focused tests passed. Brown mountain bands, cliff or lake edges and several earlier route omissions remain pending. Current work is the native rail cluster around Kulsary and Tengiz. [Southwestern Norway batch](../map_batches/campaign-review-20261203-broad_southwest_norway_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-southwest-norway-1-smoke.json)

## Zealand and southern Sweden

The Zealand and southern Sweden continuation inspected ten paired native panels and completed three hexes, including Kungsbacka and the Ringsted railway approaches. The campaign has **29,363 of 34,302** fully verified. The pass added seven reciprocal connections. The normal eight-board app load matched 337 cumulative reviewed crossings. Byte-exact replay and all 19 focused tests passed. Protected transport alignments and ambiguous lake-edge details stay pending. A 24-case southwestern Norway cluster is ready for native review. [Rail continuation batch](../map_batches/campaign-review-20261203-broad_low_baltic_2.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-low-baltic-2-smoke.json)

## Checkpoint at 29,360

The Ob basin and southern Baltic batches added 35 paired native reviews and five whole completions, including Køge, Nykøbing, Stege and Kalmar. The campaign has **29,360 of 34,302** fully verified. The ten latest batches contain 164 native reviews, 36 whole completions and 83 added reciprocal routes. The eight-board app load matched 330 cumulative reviewed crossings. Exact replay and 19 focused tests passed. Repeated protected counterpart discrepancies on river faces, ferry continuations and standard-gauge rail remain pending for individual review. The next Baltic continuation panels are rendered against the latest saved files. [Ob batch](../map_batches/campaign-review-20261203-broad_ob_1.json) [Southern Baltic batch](../map_batches/campaign-review-20261203-broad_low_baltic_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-low-baltic-1-smoke.json)

## Checkpoint at 29,355

The Moldavia and Danube Delta pass examined 15 paired native cases. Ianca, the Faurei approach, Tuzli and Orhei cleared all three verification components. The campaign now has **29,355 of 34,302** fully verified. The eight latest batches contain 129 native reviews, 31 whole completions and 68 added reciprocal routes. The normal eight-board load matched 315 cumulative reviewed crossings and six latest side edits. Exact replay and all 19 focused tests passed. The Danube bank, earlier approved route omissions and some fortress cases remain pending. Continue with new rail and district-border clusters that have both native panels available. [Moldavia batch](../map_batches/campaign-review-20261203-broad_moldavia_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-moldavia-1-smoke.json)

## Checkpoint at 29,351

The Danube and Tisza batch examined 19 paired panels and completed six hexes, including the Szentendre and Esztergom crossing area. The campaign now has **29,351 of 34,302** fully verified. The seven latest batches reviewed 114 candidates, cleared every component at 27 and added 58 reciprocal routes. Earlier approved counterpart omissions and partly overlapping bank or border features remain pending where documented. Exact replay and 19 focused tests passed. The normal eight-board load matched 305 cumulative reviewed crossings. Next inspect the rendered Moldavia and Danube Delta candidate panels. [Danube batch](../map_batches/campaign-review-20261203-broad_danube_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-danube-1-smoke.json)

## Checkpoint at 29,345

The Donbas and Volga seam batches add 26 native reviews and eleven whole hexes. In total, the six most recent batches reviewed 95 hexes. Terrain cleared at 95, map details at 39, transport at 40 and all three components at 21. The campaign now has **29,345 of 34,302** fully verified, with 51 additional reciprocal connections over these six batches. The latest crossing additions include the Debaltseve rail junction, the Shakhty approach, and linked tracks and rails at Markivka, Zhadovka and Chamzinka. The current active campaign setup was untouched. Exact replay and 19 focused tests passed. The normal app loaded all eight boards and matched 298 cumulative reviewed crossings. Continue with another native cluster of previously untouched pending records connected by rail or river, with particular attention to map seams where both native panels are present. [Donbas batch](../map_batches/campaign-review-20261203-broad_donbas_1.json) [Volga batch](../map_batches/campaign-review-20261203-broad_volga_seam_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-volga-seam-1-smoke.json)

## Checkpoint at 29,334

The next 11 interior East Prussia reviews completed Rothfließ and brought the campaign to **29,334 of 34,302**. The four latest batches recorded 69 paired reviews. Terrain cleared at 69, map details at 17, transport at 26 and all three components at 10. Five reciprocal crossings in the final batch bring the latest total of new connections to 32. Earlier approved subtype disagreements at Allenstein and Bartenstein and printed fortification sides remain pending. Exact replay and 19 focused tests passed. The normal eight-board load matched 279 reviewed crossings. The next rendered group covers Donbas and eastern Ukraine on Map 9. [East Prussia batch](../map_batches/campaign-review-20261203-broad_prussia_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-prussia-1-smoke.json)

## Checkpoint at 29,333

The next Urals, western Baltic and Gulf of Danzig passes recorded 58 native reviews. Nine fully cleared, bringing the campaign to **29,333 of 34,302**. The batches also cleared 58 terrain, 16 map-detail and 23 transport components and added 27 reciprocal crossings. Saved connections include the Fehmarn–Maribo ferry, the main line east of Nakskov, the rail junction at Tczew and the approach to Königsberg. A small portion of printed fortification, shore and previously approved opposing details remain pending. Exact replay and all 19 focused tests passed. The normal app loaded all eight boards and matched 274 cumulative reviewed crossings. Start the next pass with the other Gulf of Danzig and East Prussia candidate panels, including Elbing, Bartenstein and the Koronow reach. [Urals batch](../map_batches/campaign-review-20261203-broad_urals_2.json) [Western Baltic batch](../map_batches/campaign-review-20261203-broad_western_baltic_1.json) [Danzig batch](../map_batches/campaign-review-20261203-broad_danzig_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-danzig-1-smoke.json)

## Checkpoint at 29,324

The southern Finland and Gulf of Finland pass completes three clusters covering 72 additional hexes in the Urals, Dnieper and Finland. Across the three clusters, terrain cleared at 72, map details at 18, transport at 26 and all three components at 12. The campaign now has **29,324 of 34,302** fully verified. The 27 new reciprocal connections include the Nikopol approach, routes around Espoo and Kerava, and the west Inkoo railway. The remaining cases include shore and river separations and earlier approved transport subtypes requiring paired corrections. Exact replay and 19 focused tests passed, and the normal eight-board load matched 247 cumulative reviewed crossings. The next priority is the rendered second FB-SG cluster west of the first Urals pass, followed by the western Baltic shoreline candidates where both boards overlap. [Urals batch](../map_batches/campaign-review-20261203-broad_urals_1.json) [Dnieper batch](../map_batches/campaign-review-20261203-broad_dnieper_1.json) [Finland batch](../map_batches/campaign-review-20261203-broad_finland_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-finland-1-smoke.json)

## Checkpoint at 29,320

The contiguous Urals and Dnieper passes reviewed 48 additional hexes in two clusters. Terrain cleared at 48, map details at 14, transport at 17 and all three components at eight. The campaign stands at **29,320 of 34,302** fully verified. The paired panels confirmed 15 reciprocal transport connections, including the Nikopol approach and the Dnieper railway branches around Nesteryanka, Kirove and Voskobiinia. Earlier approved counterpart omissions and the Dnieper bank escarpment cases remain pending. Exact replay and 19 focused tests passed, and the normal eight-board load matched 235 cumulative reviewed crossings. Next compare the newly rendered FB-PG cluster in southern Finland and the Gulf of Finland. [Urals batch](../map_batches/campaign-review-20261203-broad_urals_1.json) [Dnieper batch](../map_batches/campaign-review-20261203-broad_dnieper_1.json) [Campaign load check](../audits/map_vision_pilot/target29743/broad-dnieper-1-smoke.json)

## Checkpoint at 29,312

The first single-component review examined 48 of the original 187 hexes using paired panels from native board artwork and UICFB PDF page 4. Four are now fully verified at FB-SH:2315, FB-SF:0844, Radensk (FB-QF:0004) and FB-QG:0031 on the Svir. The live queue has 120 details-only and 63 transport-only hexes left. Six reciprocal crossings were also accepted in records that remain pending. Exact replay and 19 map tests passed, and the eight-board campaign load matched 220 cumulative reviewed crossings. [Eastern batch](../map_batches/campaign-review-20261203-single_east.json) [Western batch](../map_batches/campaign-review-20261203-single_west.json) [Southern batch](../map_batches/campaign-review-20261203-single_south.json) [Border batch](../map_batches/campaign-review-20261203-single_border.json) [Campaign edge batch](../map_batches/campaign-review-20261203-single_edges.json) [Campaign load check](../audits/map_vision_pilot/target29743/single-edges-smoke.json)

Earlier approved neighbors often omit a clearly printed district border, river or route. Yuknov and the west–east rail through FB-RG:0808 need explicit subtype reconciliation. The Åland ferry entries match the original, while the earlier saved Major River requires a shoreline review. The Lubartów, Suday and western Kalisz receipts preserve earlier approved discrepancies for explicit review. The current paired receipts cover the eight transport cases with no existing opening-review deferral or prior review in this pass. Five western Scandinavian water hexes and the eastern Mamlyutka approach have clipped native evidence. The 139 earlier deferrals overlap eight cases in this pass, so every hex in the original 187 can now be traced to a paired review or an opening-review deferral. The next decision is how to handle a clearly printed feature when its counterpart already carries earlier approval. [Transport deferrals](../map_batches/campaign-review-20261203-single_transport_deferrals.json)

## Checkpoint at 29,308

Leningrad North at Lehtüsi completed, bringing the campaign to **29,308 of 34,302**. The batch added seven terrain and three map-detail verifications and two reciprocal Tilsit routes. Opening coverage is 179 of 275 placement hexes and 484 of 612 linked first approaches. Earlier reviewed counterpart entries prevent complete approval at Skuodas, the Zagorsk–Aleksandrov approach, the Volkhov junction, Metsäpirtti and the Ostrołęka–Łomża corridor. For the next pass, start with fixed placement details at FB-PG:1930 and FB-PG:0001 and the remaining components at FB-PF:2223 and FB-PH:2112. Exact replay and 19 map tests passed. The eight-board campaign load matched 214 cumulative reviewed crossings. [Batch receipt](../map_batches/campaign-review-20261203-opening_baltic_approach_tail.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-baltic-approach-tail-smoke.json)

## Checkpoint at 29,307

Kokkorevo, the east Kazan track approach and the west Kaunas road approach completed. Five reciprocal links were added. The paired edges at Shlisselburg, Novaya Ladoga, northern Molotov, Obeliai and the Sochi approach need further review of earlier entries. Exact replay, 19 map tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_fixed_remainder_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-fixed-remainder-approaches-smoke.json)

## Checkpoint at 29,304

Medgidia, Tîrgu Frumos and Zawiercie completed, bringing the campaign to **29,304 of 34,302**. The batch added seven reciprocal connections. Earlier opposing side records remain pending around Mesti, Badderen, Kysak and Verchn'aya Salda. Oświęcim and Auschwitz-Birkenau share a hex and need separate settlement and point-of-interest entries. Exact replay, 19 map tests and the eight-board load check passed. Next check paired panels near Sochi, Leningrad, Volkhov, Molotov, Kazan, Kaunas and Obeliai. [Batch receipt](../map_batches/campaign-review-20261203-opening_new_opening_linked_sites.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-new-opening-linked-sites-smoke.json)

## Checkpoint at 29,301

Sirvintos completed. The Gulf of Finland batch added five reciprocal connections and retained earlier protected entries around Ventspils and Hanko. Exact replay, 19 map tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_finnish_gulf_linked_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-finnish-gulf-linked-approaches-smoke.json)

## Checkpoint at 29,300

Troitsk completed, bringing the campaign to **29,300 of 34,302**. The Russian approach batch added five reciprocal links and verified eight terrain and six transport components. Previously reviewed opposing routes, river widths and the Barvinkha navigation limit remain pending. Exact replay, 19 map tests and the eight-board load check passed. Next compare the paired panels around Ventspils, Hanko, Leningrad, Ukmerge and Kaunas. [Batch receipt](../map_batches/campaign-review-20261203-opening_russian_linked_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-russian-linked-approaches-smoke.json)

## Checkpoint at 29,299

Hódmezővásárhely, Makó and the unnamed Szeged road approach reached full verification. The paired artwork distinguishes the local waterway lattice from physical river sides, and the batch added five reciprocal approaches. Certain prior border, transport and settlement records remain pending around Myslowice, Śrem, western Warsaw, Kanjiža and Debrecen. Exact replay, 19 map tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_central_european_linked_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-central-european-linked-approaches-smoke.json)

## Checkpoint at 29,296

Transport cleared at Sevastopol, Leninakin, Yerevan and Kremenchug. Whole-hex progress stays at **29,296 of 34,302** while earlier protected border and waterway classifications and some local fortification details remain pending. The southern pass preserves the existing Odessa Port and Taman records and documents their open questions. Exact replay, 19 map tests and the eight-board load check passed. Next pair the recently found first approaches around Poznań, Warszawa, Debrecen and Szeged. [Batch receipt](../map_batches/campaign-review-20261203-opening_fixed_southern_junctions.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-fixed-southern-junctions-smoke.json)

## Checkpoint at 29,296

Mogilev became fully verified in the fixed-placement batch. Five reciprocal routes were added around Ukmerge, Kaunas and Belgorod. The side data at Sofporog, Louhi and Cernauti still need a pass that can resolve earlier protected records. Minsk and Kaunas each have separate glyphs sharing a hex. Exact replay, 19 map tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_fixed_stitched_junctions.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-fixed-stitched-junctions-smoke.json)

## Checkpoint at 29,295

Izhevsk, Sverdlovsk and Tula completed. Six new transport links include the missing Sverdlovsk rail crossings. Current model capacity and earlier protected data still affect Lublin, Iasi, Petrozavodsk, Debrecen and Aktyubinsk. Exact replay, 19 map tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_inland_option_sites.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-inland-option-sites-smoke.json)

## Checkpoint at 29,292

Warszawa and Szeged reached full verification, bringing the map to **29,292 of 34,302**. Native panels confirmed 15 reciprocal transport crossings. Protected earlier records still affect several river and border readings. The separate Krakow and Płaszów glyphs share a hex and need a representation that preserves both. Exact replay, 19 map tests and the eight-board load check passed. Next compare the inland option sites around Debrecen, Lublin, Iasi, Tula and the eastern rail cities. [Batch receipt](../map_batches/campaign-review-20261203-opening_central_european_option_sites.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-central-european-option-sites-smoke.json)

## Checkpoint at 29,290

Ruse and Podlipki are now fully verified. The Black Sea and Russian option review added six reciprocal road or rail crossings and confirmed distinct city and port symbols at the central coastal sites. Earlier protected records or uncertain relief remain pending at Varna, Alexandroupolis, Yaroslavl, Archangel and Molotovsk. Exact replay, 19 map tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_black_sea_and_russian_option_sites.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-black-sea-and-russian-option-sites-smoke.json)

## Checkpoint at 29,288

Oksfjord, Senja Sazza and the Varanger Sud reference reached full verification, bringing the campaign to **29,288 of 34,302**. Native panels confirmed the Oksfjord gravel approach and the printed Hammerfest and Kirkenes port glyphs. Earlier river records near both ports and the transport class at Merkine remain pending. Exact replay, 19 map tests and the eight-board load check passed. Next compare option-only placements around Constanta, Ruse, Varna, Alexandroupolis and the north Russian rail cities. [Batch receipt](../map_batches/campaign-review-20261203-opening_norway_option_sites.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-norway-option-sites-smoke.json)

## Checkpoint at 29,285

The unnamed Minija coastal hex, Kalisz, Veisiejai, Tromsø and Lattevik reached full verification. Native art confirmed three reciprocal road crossings and the port and anchorage at Tromsø. Burgas port facilities, Alta’s weather-masked markings and Zlatoust’s protected river and rail records stay pending. Exact replay, 19 map tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_option_only_sites.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-option-only-sites-smoke.json)

## Checkpoint at 29,280

Urlati, the unnamed southern approach to Ploesti, the west approach to Szeged and Berettyóújfalu became fully verified, bringing the campaign to **29,280 of 34,302**. Existing rails and Tracks held and the paired district borders, minor river and fortification sides were confirmed where both endpoints were open. Hajdúböszörmény still needs a correction for earlier verified travel classes. Exact replay, 19 map tests and the eight-board load check passed. Review the option-only placement sites whose OB references are confirmed, beginning with Burgas, Kalisz, Veisiejai and the Norwegian coastal cluster. [Batch receipt](../map_batches/campaign-review-20261203-opening_banat_and_ploesti_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-banat-and-ploesti-approaches-smoke.json)

## Checkpoint at 29,276

Krasnozavodsk, Kniazhitsa and Zaolsha completed. Both new paired gray rail links cross the Vitebsk approaches. Older records block part of the Salnitsa, Beresti and Romodan readings, and the Oka navigation bar needs a separate geometry check. Exact replay, 19 map tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_oka_and_vitebsk_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-oka-and-vitebsk-approaches-smoke.json)

## Checkpoint at 29,273

The Simferopol west approach, Krymskaja, Enem and Slobodzeya became fully verified, bringing the campaign to **29,273 of 34,302**. The Crimea and Kuban approach batch added six reciprocal transport crossings. Dotted shallows at Strelka, fortification orientation near Sevastopol and the previously verified southeast border adjoining Burty remain pending. Exact replay, 19 map tests and the eight-board load check passed. Next compare stitched first approaches to Kaluga, Vitebsk and the central Dniepr placements. [Batch receipt](../map_batches/campaign-review-20261203-opening_crimea_and_kuban_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-crimea-and-kuban-approaches-smoke.json)

## Checkpoint at 29,269

Reni reached full verification from the continuous Danube and border artwork. The Carpathian and Danube review added five reciprocal roads and rail lines. Existing protected records conflict with several legible base-gauge routes. Przemysl contains a printed inland fortress, which remains for a suitable separate map field. Exact replay, 19 map tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_carpathian_and_danube_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-carpathian-and-danube-approaches-smoke.json)

## Checkpoint at 29,268

Cisowka is now verified for terrain, details and transport, bringing the campaign to **29,268 of 34,302**. The stitched Wilno and Grodno panels matched shared rivers, thick borders and triangular fortification markings. The sampled northern rail at Porechye conflicts with the previously verified Druskininkai endpoint. Domashevichi and Köldichevo share a hex and still need an appropriate representation. Relief near Wilno and Jonava remains pending. Exact replay, 19 map tests and the eight-board load check passed. Next review the railway and river approaches in southeastern Poland and Romania. [Batch receipt](../map_batches/campaign-review-20261203-opening_wilno_and_grodno_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-wilno-and-grodno-approaches-smoke.json)

## Checkpoint at 29,267

Zelenodolsk and Engels became fully verified. The eastern approach batch added five reciprocal transport crossings and confirmed the ports printed at Krasnokamsk, Zelenodolsk and Engels. Several existing saved classes conflict with native river and rail strokes around Gorky, Molotov and Kirov and remain pending. Exact replay, 19 map tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_eastern_linked_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-eastern-linked-approaches-smoke.json)

## Checkpoint at 29,265

Boyarskaya, the unnamed Yokhanga headland approach and Ponoy are now fully verified, bringing the campaign to **29,265 of 34,302**. The review added one shared rail crossing and five paired stream crossings. Relief near Murmansk and the older verified transport endpoint southwest of Tuloma remain pending. Exact replay, 19 map tests and the eight-board load check passed. Next apply evidence from the eastern approach panels around Gorky, Molotov, Kirov, Kazan and Saratov. [Batch receipt](../map_batches/campaign-review-20261203-opening_northern_linked_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-northern-linked-approaches-smoke.json)

## Checkpoint at 29,262

Kuressaare, Salaspils, Auce and Vieksniai are fully verified, bringing the campaign to **29,262 of 34,302**. The batch used saved approach connections to the fixed sites and added three reciprocal routes. The rough route from Haabneeme toward Rohuneeme conflicts with the earlier verified transport record at Rohuneeme and is logged for a separate correction. The false river suggestions produced near the Radviliškis and Panevėžys weather strip are pending. Exact replay, 19 map tests and the eight-board load check passed. Next compare the Kola and White Sea approach hexes connected to Murmansk, Louhi, Yokhanga and Korabelnoye. [Batch receipt](../map_batches/campaign-review-20261203-opening_baltic_linked_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-baltic-linked-approaches-smoke.json)

## Checkpoint at 29,258

The stitched Kuban evidence completed Krasnodar. The river-city pass added eight shared river sides and confirmed the printed unboxed ports at Kaluga, Voroshilovgrad and Saratov. Wider river classification, historical borders and navigation limits are documented as pending where earlier records or edge placement need a second comparison. Exact replay, 19 map tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_eastern_waterways.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-eastern-waterways-smoke.json)

## Checkpoint at 29,257

The western district hex FB-PF:0040 and the unnamed Izmail approach FB-PE:1624 are now fully verified, bringing the campaign to **29,257 of 34,302**. Paired artwork confirmed six shared fortification, river or border crossings. Opposite reviewed records still conflict at Lomza, Sniatyn and two Bug-sector placements. The fortification strip near Drochea remains pending. Exact replay, 19 focused tests and the eight-board load check passed. Next compare the river cities around Krasnodar, Novorossiysk, Gorky, Molotov, Kirov, Kaluga, Voroshilovgrad and Saratov. [Batch receipt](../map_batches/campaign-review-20261203-opening_western_border_edges.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-western-border-edges-smoke.json)

## Checkpoint at 29,255

Rohuneeme became fully verified after the broad blue artwork was matched to the sea/air zone outline. Five reciprocal rail crossings were added around Tallinn, Riga and Rokiškis, and Rokiškis transport cleared. Conflicting border records at Hogland and river records at Morzhovets remain pending. Exact replay, 19 focused tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_riga_and_tallinn.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-riga-and-tallinn-smoke.json)

## Checkpoint at 29,254

Tsypnavolok, Kildin Island and Salme became fully verified, and paired artwork confirmed six reciprocal road and rail crossings along the Kola coast and Estonia. Coastal relief at Gadzhiyevo and Polyarny, the Murmansk stream and the opposing river classification at FB-PG:0622 remain pending. Exact replay, 19 focused tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_kola_and_salme.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-kola-and-salme-smoke.json)

## Checkpoint at 29,251

Leskolovo and Leningrad East reached full verification, bringing the map to **29,251 of 34,302**. Eight route crossings and the printed fortress marks at Hanko, Oranienbaum and Kronstadt were confirmed. Coastal and navigation details at these sites and Volkhov remain pending. Next pair the Kola sites and coastal approaches at Tsypnavolok, Gadzhyevo, Kildin, Polyarny, Murmansk and Salme. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_leningrad_and_hanko.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-leningrad-and-hanko-smoke.json)

## Checkpoint at 29,249

Izmail reached full verification, bringing the map to **29,249 of 34,302**. Birštonas and Wilno transport and Bialystok details cleared. The remaining questions involve exact river/border attribution and the Bialystok southeast rail subtype. The next paired cluster follows Hanko, Oranienbaum, Kronstadt, Leningrad East and Volkhov. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_izmail_and_wilno_fixed_sites.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-izmail-and-wilno-fixed-sites-smoke.json)

## Checkpoint at 29,248

Plesna, Jelgava and Akmenė brought the map to **29,248 of 34,302** fully verified. The Baltic batch added 11 reciprocal links. Ventspils southwest route selection, the Mažeikiai river bend and the Šiauliai northeast gauge remain pending. Next inspect the paired Izmail, Birštonas, Wilno and Bialystok candidates. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_lithuanian_fixed_sites.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-lithuanian-fixed-sites-smoke.json)

## Checkpoint at 29,245

Fălești, Nisporeni and Nikolaev reached full verification, bringing the map to **29,245 of 34,302**. The batch added five reciprocal links and confirmed the printed Nikolaev port. A Kamenets gauge, the directional markings at Drochea, and the Odessa Port approaches remain pending. Next check remaining fixed Baltic sites around Plesna, Jelgava, Mažeikiai and Akmenė. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_moldova_and_nikolaev.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-moldova-and-nikolaev-smoke.json)

## Checkpoint at 29,242

Augustów brought the map to **29,242 of 34,302**. The Suwalki and Neman batch added four reciprocal links and cleared several terrain and detail components. The west Monki boundary, southeast Lyck boundary, and saved west transport at Skunda and FB-PG:0101 remain pending. Next inspect fixed southern sites at Kamenets-Podol’skiy, Drochea, Fălești, Nisporeni, Nikolaev and Odessa Port. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_suwalki_and_neman_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-suwalki-and-neman-approaches-smoke.json)

## Checkpoint at 29,241

Imatra and Naystenyarvi reached full verification and brought the campaign to **29,241 of 34,302**. Five new reciprocal crossings were recorded. The Lyaskelya east gauge, weather and rails at Vainikkala, Pölläkkälä directional markings and the Tbilisi approach river await review. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_karelia_and_tbilisi_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-karelia-and-tbilisi-approaches-smoke.json)

## Checkpoint at 29,239

The Kėdainiai–Jonava approach at FB-PG:0501 brought the map to **29,239 of 34,302**. The batch cleared six terrain and four transport components and added six route crossings. Still pending are conflicting river suggestions under the weather stripe, an extra northwest Plungė approach spur, and the saved northwest gauge on the Tartu approach. Next inspect paired approaches around Kurkiyeki, Vainikkala, Sortavala and Pölläkkälä. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_tartu_and_kelme_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-tartu-and-kelme-approaches-smoke.json)

## Checkpoint at 29,238

The approach southeast of Voronezh at FB-QF:1832 brought the map to **29,238 of 34,302**. Other Orel and Bialystok approaches cleared independently supported terrain, transport or boundary details. The mismatching northeast Naryshkino rail, southeast Zmiyevka rail subtype, and the southern Narew-side coverage remain pending. Next inspect the paired approaches around Tartu, Kelme and Kėdainiai. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_orel_and_bialystok_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-orel-and-bialystok-approaches-smoke.json)

## Checkpoint at 29,237

Werchrata, Grajduri and FB-PF:1610 reached full verification, bringing the map to **29,237 of 34,302**. Beresti and Floresti retain route or river questions. FB-PF:0119 is protected by a saved map-editor flag. Next check the paired Orel, Voronezh and Bialystok approaches. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_dniester_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-dniester-approaches-smoke.json)

## Checkpoint after Grodno and Brzesc

The Grodno and Brzesc approach review cleared six terrain, one detail, and three transport components and added two printed links. The whole count stayed at **29,234** because each reviewed approach still had a blocked component. Retained the saved conflicts involving rail placement, border subtype, directional markings or two features within one hex. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_grodno_brzesc_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-grodno-brzesc-approaches-smoke.json)

## Checkpoint at 29,234

Strizhavka and Voroshilovsk reached full verification, bringing the map to **29,234 of 34,302**. The same review cleared six terrain, five detail and two transport components with three new links. Existing route disagreements near Zhitomir and Cherkassy and the obscured river face at Salnitsa remain pending. Next check the paired Grodno and Brzesc approaches, including Porechye, Sokolka and Chelm. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_vinnitsa_and_cherkassy_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-vinnitsa-and-cherkassy-approaches-smoke.json)

## Checkpoint at 29,232

Kharkov South, Pidhorodne, FB-QF:0814, Zustrichnyi and Musiivka brought the map to **29,232 of 34,302**. Saksa gained terrain and detail verification while the southeast route class remains pending. Two printed railway links and four shared river sides were recorded. Next pair the approaches around Vinnitsa, Zhitomir, Ostropol and Cherkassy. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_kharkov_and_dniepr_outer.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-kharkov-and-dniepr-outer-smoke.json)

## Checkpoint at 29,227

Southern Astara and Dniprodzerzhynsk reached full verification, bringing the map to **29,227 of 34,302**. Zaporozhe gained verified transport, and three reciprocal rail crossings were added. Its reservoir edge and existing internal-border entry remain pending, as do the route annotation near Vorotynsk and the border details near Kremenchug. Next check the paired Dniepr and Kharkov approaches at FB-QF:1120, FB-QF:0615, FB-QF:0814, FB-QF:0613, FB-QF:0211 and FB-QF:0110. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_dniepr_and_astara_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-dniepr-and-astara-approaches-smoke.json)

## Checkpoint at 29,225

Heinjoki and Terespol reached full verification, bringing the map to **29,225 of 34,302**. The Cisowka diamond and shared Future Border and Minor River were recorded while shaded terrain remains pending. Sortavala, Lehtkusi and the Wilno approach retain their documented terrain or boundary questions. The next paired cluster includes FB-RE:2717, FB-PF:2004, FB-QF:0946, FB-QF:0116, FB-QF:0614 and FB-QF:0711. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_first_approach_terrain.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-first-approach-terrain-smoke.json)

## Checkpoint at 29,223

Simferopol reached full verification, bringing the map to **29,223 of 34,302**. Novorossiysk and Taman transport cleared, Sochi details cleared, and four route crossings were added. Fortifications at Sevastopol, strait details at Taman and the northeast Sochi route classification remain pending. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_black_sea_ports.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-black-sea-ports-smoke.json)

## Checkpoint at 29,222

Kurkiyeki, the Viipuri east approach, the adjacent coastal hex and Kandalaksha brought the campaign to **29,222 of 34,302**. The batch added 12 reciprocal links. Sortavala's boundary details and the flagged gauge discrepancies at Viipuri and Louhi remain pending. Next compare the remaining fixed Black Sea sites and first approaches around Simferopol, Novorossiysk, Sevastopol, Sochi and Taman. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_northern_rail.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-northern-rail-smoke.json)

## Checkpoint at 29,218

Paired native artwork from adjoining boards completed Vitebsk and Vyazma and recovered five printed rail or road links. Kaunas and Voronezh remain pending where city markings or the navigation annotation obscure the remaining checks. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_stitched_junctions.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-stitched-junctions-smoke.json)

## Checkpoint at 29,216

Rzhev and Kazan reached full verification, bringing the map to **29,216 of 34,302**. Gorky, Molotov, Kirov and Saratov gained verified transport, with their river widths, confluences or bordering details still pending. This batch added 11 reciprocal routes. Next use the calibrated adjoining boards for clipped Vitebsk, Vyazma, Voronezh and Kaunas. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_rail_hubs.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-rail-hubs-smoke.json)

## Checkpoint at 29,214

Sambor reached full verification, bringing the map to **29,214 of 34,302**. Four detail components and two transport components cleared in western Ukraine. The Krasne gauge and approach alignment, Lviv's second printed location, Berdichev's dashed track and the directional symbols at Sokal and Cernauti remain pending. Next check the rail junctions at Rzhev, Gorky, Molotov, Kirov, Kazan and Saratov. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_sambor_routes.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-sambor-routes-smoke.json)

## Checkpoint at 29,213

Kharkov West, Kharkov East and Poltava reached full verification, bringing the campaign to **29,213 of 34,302**. Kaluga transport also cleared. Kaluga's Oka navigation-limit detail, clipped Voronezh board art, the Belgorod southeast rail classification and Kremenchug's southern boundaries remain pending. Next pair western Ukraine around Krasne, Berdichev, Sambor and Cernauti. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_kharkov_approaches.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-kharkov-approaches-smoke.json)

## Checkpoint at 29,210

The Caucasus review completed Kobuleti, Batumi and Zhdanovsk, bringing the map to **29,210 of 34,302** fully verified hexes. It added the Kobuleti–Batumi railway and the missing shared west border of Batumi. The fields at Leninakin and Yerevan and the Arctic shoreline candidates remain pending for the route, border, or marine-band questions in the receipt. Next review the inland routes and paired waterways at Kharkov West, Kharkov East and Poltava. Exact replay, 19 tests and the eight-board load check passed. [Batch receipt](../map_batches/campaign-review-20261203-opening_caucasus_coast.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-caucasus-coast-smoke.json)

The rail east of Panevėžys is a continuous black barred line toward Rokiškis. Its stroke matches the confirmed Low Capacity Railway southwest and northwest of Panevėžys and differs from the gray broad-gauge line to the northeast. Two saved reciprocal records between FB-PG:0603, FB-PG:0703 and FB-PG:0803 use Broad Gauge Low Cap RR, while the same printed line onward uses Low Capacity Railway. Confirm those two edits together before changing the verified neighboring transport records.

## Checkpoint at 29,207

Paired review of five fixed opening sites completed Korabelnoye **FB-QH:1314** and Dnipropetrovsk **FB-QF:0714**. The campaign now has **29,207 of 34,302** fully verified hexes. Five river sides were recorded at both endpoints, and the unboxed Dnipropetrovsk anchor was confirmed. Łomża, Sniatyn and Voroshilovgrad remain pending. [Batch receipt and deferrals](../map_batches/campaign-review-20261203-opening_river_mouth_details.json)

Exact replay and all 19 focused tests passed. The offscreen campaign window loaded all eight boards, all seven updated hexside records and the 24 earlier route crossings. [Campaign load check](../audits/map_vision_pilot/target29743/opening-river-mouth-final-smoke.json)

## Checkpoint at 29,205

Review of three fixed opening sites completed **Ungheni FB-PF:1408**, bringing the campaign to **29,205 of 34,302** fully verified. The native artwork shows the Prut and international border on two shared sides, which were added to both endpoints. The dark marine band at Rohuneeme and the saved southwest border at Brovary remain pending. The opening inventory has **119 of 219** fixed sites, **10 of 56** option-only sites and **420 of 515** first connected neighbors fully verified. [Batch receipt](../map_batches/campaign-review-20261203-opening_close_details.json) [Current queue](verification-queue.json)

Exact backup replay matched the saved files, all 19 focused tests passed, and the offscreen campaign window loaded all eight boards with the three updated hexside records and 24 earlier route crossings. [Campaign load check](../audits/map_vision_pilot/target29743/opening-close-final-smoke.json)

## Checkpoint at 29,204

The Bug and Grodno review verified four fixed opening hexes, bringing the total to **29,204 of 34,302**. **539** remain toward **29,743**, and **5,098** remain campaign-wide. Rayonnaya, Grodno, Hajnowka and FB-PF:0434 gained verified map details after pairing the native river and border artwork with its two saved endpoint fields. Neighboring review statuses were preserved. [Batch receipt and paired side evidence](../map_batches/campaign-review-20261203-opening_bug_details.json) [Current queue](verification-queue.json)

The opening inventory has **128 of 275** fully verified placement hexes, including **118 of 219** fixed sites and **10 of 56** option-only sites. **420 of 515** first road or rail neighbors outside the placements are fully verified. Exact replay matched the saved files, and all 19 focused map tests passed. The offscreen campaign window loaded all eight boards, all 24 new route crossings, and the 11 updated hexside records from this batch. [Opening setup evidence](../audits/opening_setup/june_ii_1941.json) [Campaign load check](../audits/map_vision_pilot/target29743/opening-bug-final-smoke.json)

## Checkpoint at 29,200

The details-only follow-up reached **29,200 of 34,302** fully verified hexes. **543** remain toward **29,743**, and **5,102** remain campaign-wide. The component totals are **29,605** terrain, **29,223** map details and **30,529** transport. The reviewers matched six remaining details at Gori, Kurkijoki, Dzerzhinsk, Cherkassy, Odessa and Orel. Orel's west river side was added to both empty endpoint fields. [Details batch and recount](../map_batches/campaign-review-20261203-opening_detail_stretches.json) [Current queue](verification-queue.json)

The opening inventory at that checkpoint had **124 of 275** fully verified placement hexes, including **114 of 219** fixed sites and **10 of 56** option-only sites. **420 of 515** first road or rail neighbors outside the placements were fully verified. The detail review retained transport and opening setup rows byte for byte. The first app load exposed missing facility and anchorage fields at Cherkassy. The corrected record uses the printed anchor's fields and replays exactly from backup. The app then loaded all eight boards and all 24 newly saved crossings. [Campaign load check](../audits/map_vision_pilot/target29743/opening-stretches-final-smoke.json)

## Checkpoint at 29,194

Two opening route reviews added **8** fully verified hexes, bringing the campaign to **29,194 of 34,302**. **549** remain toward **29,743**, and **5,108** remain campaign-wide. The review verified eight map-detail components and sixteen transport components and added 24 reciprocal crossings while preserving the prior route records. [Western batch](../map_batches/campaign-review-20261203-opening_route_stretches.json) [Eastern batch](../map_batches/campaign-review-20261203-opening_eastern_stretches.json) [Current queue](verification-queue.json)

The fully verified fixed placements are Kėdainiai, Slonim, Zhlobin, Kowel, Zhitomir, Ostropol, Vinnitsa and Myrgorod. Panevėžys picked up two independently legible rail connections and remains pending for the eastbound subtype. The inventory has **118 of 275** fully verified placement hexes and **420 of 515** fully verified first road or rail neighbors outside those placements. Exact replay matched the saved files after each batch, and the 19 focused map tests passed. [Opening setup evidence](../audits/opening_setup/june_ii_1941.json)

## Checkpoint at 29,186

The opening placement and approach review added **5** fully verified hexes, reaching **29,186 of 34,302**. **557** remain toward **29,743**, and **5,116** remain campaign-wide. The component totals are **29,605** terrain, **29,209** map details and **30,513** transport. The source-backed opening inventory has **110 of 275** fully verified placement sites and **416 of 500** fully verified first road or rail neighbors outside those placement sites. [Batch receipt and recount](../map_batches/campaign-review-20261203-opening_placements_and_approaches.json) [Current queue](verification-queue.json)

The review prioritized 168 pending placement sites and 84 pending approaches. Checks against the printed Order of Battle, native boards and UICFB PDF page 4 completed Padilski, Yokhanga and Iwacewicze and the first rail approaches at Fastov and Synelnykove. Five printed crossings were added after matching both approaches. Panevėžys gained verified map details and remains pending for transport. Korabelnoye gained a point of interest and a Track crossing, with the coastal channel still pending. [Batch evidence and deferrals](../map_batches/campaign-review-20261203-opening_placements_and_approaches.json)

Exact replay from the pre-pass backup matched the saved data. All 19 focused map tests passed. The offscreen campaign window loaded all eight boards and matched each of the five saved crossings. [Campaign load check](../audits/map_vision_pilot/target29743/opening-placements-load-smoke.json)

## Checkpoint at 29,181

The details-only pass added **5** fully verified hexes for a total of **29,181 of 34,302**. **562** remained toward **29,743**, and **5,121** remained campaign-wide. Terrain stood at **29,603**, map details reached **29,203**, and transport stood at **30,511**. There were **47** hexes with only map details pending at that checkpoint. [Batch and recount](../map_batches/campaign-review-20261203-details_only_native.json)

The reviewer screened all 52 details-only hexes and enlarged 37 with their original boundaries and adjacent map art. The approved readings added Slutsk, Stanislawow, Romanovka and Vilniansk, and confirmed the two existing border records at Map 9 FB-RF:1121. Apparent omissions with conflicting saved values stay pending, including the Track at FB-PF:0837 and the unrecorded border on side 2 at FB-SG:1711. The transport file and map-review flags matched the pre-pass versions byte for byte.

## Checkpoint at 29,176

This pass verified **8** more canonical playable hexes, reaching **29,176 of 34,302** across terrain, map details and transport. **567** remain toward **29,743**. The component totals are **29,603** terrain, **29,198** map details and **30,511** transport. A replay from the recovery archive matched both live mapping files byte for byte. [Campaign recount](../audits/map_vision_pilot/target29743/reciprocal-recheck-recount.json) [Current queue](verification-queue.json)

The pass measured 1,840 candidates outside the two most recent visual batches, visually screened 432 candidates and rechecked 394 previously deferred readings. Fifteen hexes appeared in both groups. The pass left 803 distinct candidates pending, including 300 with conflicting saved reciprocal fields and 187 with unresolved transport patterns or alignment. Matching both printed riverbanks resolved the three archived cases that qualified. [Batch receipt](../map_batches/campaign-review-20261203-target29743-reciprocal_recheck.json) [Selected deferrals](../audits/map_vision_pilot/target29743/reciprocal-recheck-deferrals.json)

All 63 focused map tests passed. Open Campaign loaded all eight boards offscreen and matched the saved component totals. For an interactive spot check, open Map 5 hex FB-PG 1403 at Druya. Compare the Major River on sides 0 and 5 with the opposite sides of their neighbors. [Campaign load check](../audits/map_vision_pilot/target29743/reciprocal-recheck-smoke.json)

## Checkpoint at 29,168

This pass verified **15** more canonical playable hexes, reaching **29,168 of 34,302** across terrain, map details and transport. **575** remain toward **29,743**. The component totals are **29,595** terrain, **29,190** map details and **30,506** transport. A replay from the recovery archive matched both live mapping files byte for byte. [Campaign recount](../audits/map_vision_pilot/target29743/saved-crossings-recount.json) [Current queue](verification-queue.json)

The pass measured 2,560 candidates and prioritized records with saved transport links. It visually screened 720 hexes and examined their six sides at enlarged scale for 499 of them. It left 705 screened candidates pending. The pass confirmed nine printed points of interest and added nine reciprocal transport connections. These include four Track crossings, three Broad Gauge High Capacity Railway crossings and two Broad Gauge Low Capacity Railway crossings. [Batch receipt](../map_batches/campaign-review-20261203-target29743-saved_crossings.json) [Selected deferrals](../audits/map_vision_pilot/target29743/saved-crossings-deferrals.json)

All 63 focused map tests passed. Open Campaign loaded eight boards offscreen and matched the saved component totals. For an interactive spot check, open Map 12 hex FB-QE 2922. Compare the printed point of interest at Kochubeyevskoye, the Kuban Minor River along sides 0, 1 and 5, and the railway links across sides 1, 2 and 4. [Campaign load check](../audits/map_vision_pilot/target29743/saved-crossings-smoke.json)

## Checkpoint at 29,153

This pass verified **82** more canonical playable hexes, reaching **29,153 of 34,302** across terrain, map details and transport. **590** remain toward **29,743**. The component totals are **29,580** terrain, **29,175** map details and **30,491** transport. A replay from the recovery archive matched both live mapping files byte for byte. [Campaign recount](../audits/map_vision_pilot/target29743/campaign-components-recount.json) [Current queue](verification-queue.json)

The pass measured 1,863 unique candidates, prioritizing partially verified hexes and hexes with pending transport and no saved links. It visually screened 1,032 candidates and examined all six sides at enlarged scale for 531. It left 950 screened candidates pending where evidence or saved fields could not be reconciled. The pass confirmed eight printed settlements and points of interest and added two Track crossings after matching both printed approaches. [Batch receipt](../map_batches/campaign-review-20261203-target29743-remaining_components.json) [Selected deferrals](../audits/map_vision_pilot/target29743/campaign-components-deferrals.json)

All 63 focused map tests passed. Open Campaign loaded all eight boards offscreen and matched the saved component totals. For an interactive spot check, open Map 5 hex FB-PH 2821 and follow the Tracks through sides 1 and 4. On the same board, open BK-TI 1412 to check Glacier and the high mountain markings on sides 0, 1 and 2. [Campaign load check](../audits/map_vision_pilot/target29743/campaign-components-smoke.json)

## Checkpoint at 29,071

This pass verified **14** more canonical playable hexes, reaching **29,071 of 34,302** across terrain, map details and transport. **672** remain toward **29,743**. The component totals are **29,499** terrain, **29,093** map details and **30,454** transport. A replay from the recovery archive matched both live mapping files byte for byte. [Campaign recount](../audits/map_vision_pilot/target29743/unread-joins-recount.json) [Current queue](verification-queue.json)

The pass measured 1,521 previously unreviewed board-join candidates with six reciprocal approaches. It visually screened 864 and enlarged all six sides for 399. The 850 unresolved cases screened visually remain pending. Conflicting saved reciprocal fields, uncertain route subtypes and obscured markings limited approvals. The pass confirmed six named settlements and added one Track and one Broad Gauge Low Capacity Railway crossing after matching both printed approaches. [Batch receipt](../map_batches/campaign-review-20261203-target29743-unread_board_joins.json) [Selected deferrals](../audits/map_vision_pilot/target29743/unread-joins-deferrals.json)

All 63 focused tests passed. Open Campaign loaded all eight boards offscreen and matched the saved component totals. For an interactive spot check, open printed hex 2612 in FB-RG on Map 6 and follow the Track from Angasyak through side 1. On Map 9, open printed hex 1934 in FB-QF and follow the Broad Gauge Low Capacity Railway from Uglyanets through side 3. [Campaign load check](../audits/map_vision_pilot/target29743/unread-joins-smoke.json)

## Checkpoint at 29,057

This pass verified **57** more canonical playable hexes, reaching **29,057 of 34,302** across terrain, map details and transport. **686** remain toward **29,743**. The component totals are **29,485** terrain, **29,079** map details and **30,446** transport. A replay from the recovery archive matched both live mapping files byte for byte. [Campaign recount](../audits/map_vision_pilot/target29743/join-frontier-recount.json) [Current queue](verification-queue.json)

The review screened 2,467 unique candidates within 1,850 native pixels of interior board joins. It inspected 452 of those using native artwork, six reciprocal sides and the terrain key on UICFB PDF page 4. The 395 unresolved candidates remain pending. The pass confirmed seven printed points of interest and added one Track after matching its dashed approaches across the join on Map 9. [Batch receipt](../map_batches/campaign-review-20261203-target29743-native_join_frontier.json) [Selected deferrals](../audits/map_vision_pilot/target29743/join-frontier-deferrals.json)

All 63 focused tests passed. Open Campaign loaded all eight boards offscreen and matched the saved count. For an interactive spot check, open Map 9 and inspect side 3 of printed hex 2300 in FB-SG. Follow the Track to side 0 of its FB-SF neighbor. On Map 6, inspect the printed Point of Interest at 0311 in FB-SH and check its Igrim label. [Campaign load check](../audits/map_vision_pilot/target29743/join-frontier-smoke.json)

## Checkpoint at 29,000

This pass verified **97** more canonical playable hexes, reaching **29,000 of 34,302** across terrain, map details and transport. **743** remain toward **29,743**. The component totals are **29,431** terrain, **29,022** map details and **30,415** transport. The recovery archive replayed the live mapping byte for byte. [Campaign recount](../audits/map_vision_pilot/target29743/join-corridors-recount.json) [Current queue](verification-queue.json)

The pass screened 1,025 candidates within 350 native pixels of the interior board joins and inspected 326 in detail. Of those, 229 remain pending. The artwork confirmed five printed points of interest. Eighteen approvals matched saved transport crossings, including four whose transport review was still pending. Saved transport connections matched the pre-pass file byte for byte. [Batch receipt](../map_batches/campaign-review-20261203-target29743-native_join_corridors.json) [Selected deferrals](../audits/map_vision_pilot/target29743/join-corridors-deferrals.json)

All 63 focused tests passed. Open Campaign loaded all eight boards offscreen and matched the saved count. For an interactive spot check, inspect the two Track approaches at Matreno Gezovo, printed 1725 on Map 8 in FB-QF, and the shoreline at printed 1522 on Map 2 in FB-QH. [Campaign load check](../audits/map_vision_pilot/target29743/join-corridors-smoke.json)

## Checkpoint at 28,903

This pass verified **81** more canonical playable hexes, reaching **28,903 of 34,302** across terrain, map details and transport. **840** remain toward **29,743**. The component totals are **29,334** terrain, **28,925** map details and **30,358** transport. The recovery archive replayed the live mapping byte for byte. [Campaign recount](../audits/map_vision_pilot/target29743/native-joins-recount.json) [Current queue](verification-queue.json)

The existing campaign layout aligned original, unscaled pixels from neighboring boards for 556 candidates. The pass reviewed 197 candidates using their printed hex and reciprocal sides, and checked terrain and symbols against UICFB PDF page 4. Of those, 116 remain pending. Reasons include incomplete printed approaches, conflicting saved sides, and symbols whose terrain or transport details need further review. [Batch receipt](../map_batches/campaign-review-20261203-target29743-native_board_joins.json) [Selected deferrals](../audits/map_vision_pilot/target29743/native-joins-deferrals.json)

All 63 focused tests passed. Open Campaign loaded all eight boards offscreen and matched the saved count. For an interactive spot check, inspect the Wadi at printed 1546 on Map 12 in FB-SE and the Major River at printed 2100 on Map 9 in FB-QG. [Campaign load check](../audits/map_vision_pilot/target29743/native-joins-smoke.json)

## Checkpoint at 28,822

This pass verified **26** more canonical playable hexes, reaching **28,822 of 34,302** across terrain, map details and transport. **921** remain toward **29,743**. The component totals are **29,253** terrain, **28,844** map details and **30,280** transport. The three recovery archives replayed both live mapping files byte for byte. [Campaign recount](../audits/map_vision_pilot/target29743/rim-and-archive-recount.json) [Current queue](verification-queue.json)

The original boards and UICFB PDF page 4 supported 19 approvals along the southern campaign edge, five reciprocal river approvals and two archived Track reviews. The campaign-edge checks used both banks where the adjacent hex is playable and the complete printed side where the campaign ends. Obscured boundaries, incomplete seam artwork and uncertain route subtypes remain pending. [Selected deferrals](../audits/map_vision_pilot/target29743/rim-and-archive-deferrals.json)

All 63 focused tests passed. Open Campaign loaded eight boards offscreen and matched the saved count. For an interactive spot check, inspect the Desert and Wadi sides at printed 0548 on Map 12 in MN-RD, then check the four Track approaches around Logovo at printed 2403 on Map 5 in FB-PG. [Campaign load check](../audits/map_vision_pilot/target29743/rim-and-archive-smoke.json)

## Checkpoint at 28,796

The larger pass screened **241** coastal and water candidates and fully verified **25** from the **28,771** baseline. The saved campaign is at **28,796 of 34,302** across terrain, map details and transport, with **947** remaining toward **29,743**. The component totals are **29,229** terrain, **28,820** map details and **30,258** transport. The three recovery archives replayed exactly and the saved queue matches the recount. [Larger-batch recount](../audits/map_vision_pilot/target29743/larger-batch-recount.json) [Current queue](verification-queue.json)

The original calibrated boards and UICFB PDF page 4 support the shoreline, island, border and navigation-hazard decisions. The pass filled two missing reciprocal border sides in an earlier assistant-reviewed record and corrected three imported river suggestions to match the water artwork on both sides. Cases with unclear terrain, route markings, or printed numbering remain pending. [Selected deferrals](../audits/map_vision_pilot/target29743/larger-batch-deferrals.json)

The 63 focused tests passed. Open Campaign loaded all eight boards offscreen and reproduced the live counts. For a desktop spot check, inspect the island or shore sliver at printed 1033 on Map 3's FB-RH region and the two International Border sides at printed 0502 on Map 11's MN-PE region. [Campaign load check](../audits/map_vision_pilot/target29743/larger-batch-smoke.json)

## Checkpoint at 28,771

The continuation verified **18** additional playable hexes from the **28,753** baseline, reaching **28,771 of 34,302** across terrain, map details and transport. **972** remain toward **29,743**. The component totals are **29,204** terrain, **28,795** map details and **30,236** transport. Five backed-up batches replayed the live terrain and transport files byte for byte, and the saved queue agrees with the recount. [Continuation recount](../audits/map_vision_pilot/target29743/continuation-recount.json) [Current queue](verification-queue.json)

The review used original calibrated board artwork and UICFB PDF page 4. It added 12 printed transport connections and filled four reciprocal Wadi omissions in earlier assistant-reviewed records. Existing transport links and protected editor records were preserved. Obscured crossings and uncertain directional features remain pending. [Continuation deferrals](../audits/map_vision_pilot/target29743/continuation-deferrals.json)

The 63 focused tests passed. Open Campaign loaded all eight boards offscreen and reproduced the recount. For a desktop spot check, open Map 12's FB-SE region at printed hex 2409 and inspect the two adjacent Wadi sides. Open Map 8's FB-PF region at printed hex 2146 and follow the two Broad Gauge High Cap RR approaches through Talachyn. [Campaign load check](../audits/map_vision_pilot/target29743/continuation-campaign-smoke.json)

## Checkpoint at 28,753

This pass verified **10** additional playable hexes from the **28,743** baseline, reaching **28,753 of 34,302** across terrain, map details and transport. **990** remain toward the requested **29,743**. Saved component totals are **29,191** terrain, **28,780** map details and **30,223** transport. The three recovery archives replayed exactly and the saved queue agrees with the recount. [Integrity recount](../audits/map_vision_pilot/target29743/integrity-recount.json) · [Current queue](verification-queue.json)

The review used the original calibrated board artwork and UICFB PDF page 4. The pass checked coastal polygons, navigation stipple and the printed approaches to existing tracks. Six printed routes remain pending because an opposite record is protected or deferred. A Desert candidate remains pending because the calibrated location and the printed hex number disagree. [Material deferrals](../audits/map_vision_pilot/target29743/material-deferrals.json)

The 63 focused map tests passed. Open Campaign loaded all eight boards offscreen and matched the saved counts. For a desktop spot check, use printed hex 2614 in Map 11's MN-OE region for Mantoudi and its Point of Interest symbol. Use printed hex 0504 in Map 6's FB-SG region for the Hills and Woods terrain and the two Track approaches. [Campaign load check](../audits/map_vision_pilot/target29743/live-campaign-smoke.json)

## Checkpoint at 28,743

This pass reached **28,743 of 34,302** canonical playable hexes verified for terrain, map details, and transport. It added **22** since 28,721, leaving **386** toward 29,129. The component totals are **29,181** terrain, **28,770** map details, and **30,219** transport. [Integrity recount](../audits/map_vision_pilot/target29129/integrity-recount.json)

The pass used saved v2 terrain predictions by canonical key and made approval decisions from the original calibrated boards. It restored nine printed ferry links after checking both approaches, checked inland shorelines that resemble shared rivers, and reread boundary and settlement symbols. The Kea crossing from printed Map 11 hex 2907 remains pending because the art indicates a crossing on side 5 and the opposite transport record is already marked verified without that connection. [Ferry review](../map_batches/campaign-review-20261203-target29129-native_ferry_channel_rechecks.json) [Current queue](verification-queue.json)

The 49 focused tests passed. Open Campaign loaded all eight boards offscreen and reproduced the saved counts. Interactive desktop verification remains pending. [Campaign load check](../audits/map_vision_pilot/target29129/live-campaign-smoke.json)

## Checkpoint at 28,721

The latest pass reached **28,721 of 34,302** canonical playable hexes verified for terrain, map details, and transport. It added **113** since 28,608, leaving **408** toward 29,129. The component totals are **29,159** terrain, **28,748** map details, and **30,208** transport. [Integrity recount](../audits/map_vision_pilot/target29129/integrity-recount.json)

The review matched saved v2 terrain predictions by canonical key and made approvals from the original calibrated artwork. It checked water obscured by map lettering, shared river and wadi markings, boundary profiles, and printed port and settlement symbols. A follow-up corrected two Waterways terrain labels in this pass. Unreadable edges, ambiguous markings, and shared-edge conflicts with previously verified records remain pending. [Waterways correction](../map_batches/campaign-review-20261203-target29129-native_waterways_transcription.json) [Current queue](verification-queue.json)

The 49 focused map tests passed. Open Campaign loaded all eight boards offscreen and reproduced the saved counts. Interactive desktop verification remains pending. [Campaign load check](../audits/map_vision_pilot/target29129/live-campaign-smoke.json)

## Checkpoint at 28,608

The latest pass reached **28,608 of 34,302** canonical playable hexes verified for terrain, map details, and transport. It added **61** since 28,547, leaving **521** toward 29,129. The component totals are **29,048** terrain, **28,636** map details, and **30,124** transport. [Integrity recount](../audits/map_vision_pilot/target29129/integrity-recount.json)

The pass matched saved v2 terrain predictions by canonical key and used the calibrated original artwork and UICFB terrain key to make each decision. It checked open water beneath map lettering, printed route connections, boundary widths where roads cross them, and the Waterways and Irrigation Intensive terrain patterns. Bronnitsa remains pending because the width of the water marking and the proposed Track crossing on side 4 need separate readings. [Review receipt](../map_batches/campaign-review-20261203-target29129-native_named_island_edges.json) [Current queue](verification-queue.json)

The 49 focused map tests passed. Open Campaign loaded all eight boards offscreen and reproduced the saved counts. Interactive desktop verification remains pending. [Campaign load check](../audits/map_vision_pilot/target29129/live-campaign-smoke.json)

## Checkpoint at 28,547

The continuation reached **28,547 of 34,302** canonical playable hexes verified for terrain, map details, and transport. It added **85** from 28,462 and leaves **582** toward 29,129. The component totals are **28,991** terrain, **28,575** map details, and **30,101** transport. [Integrity recount](../audits/map_vision_pilot/target29129/integrity-recount.json)

The review used original calibrated board art with the saved v2 predictions matched by canonical key. It revisited shared water markings, retained road and railway types, directional fortifications, and fully printed map-seam polygons. An enlarged source check corrected the spelling of Miyaneh and reopened transport review at Yuknov after a printed rail tie conflicted with the saved Tarmac Road. [Native recheck](../map_batches/campaign-review-20261203-target29129-native_second_transcription_read.json) [Current queue](verification-queue.json)

The 49 focused map tests passed. Open Campaign loaded all eight boards offscreen and reproduced the saved counts. Interactive desktop verification remains pending. [Campaign load check](../audits/map_vision_pilot/target29129/live-campaign-smoke.json)

## Checkpoint at 28,462

This pass reached **28,462 of 34,302** canonical playable hexes verified for terrain, map details and transport. The net gain is **333** from 28,129, leaving **667** toward the 29,129 target. The component totals are **28,909** terrain, **28,489** map details and **30,050** transport. [Integrity recount](../audits/map_vision_pilot/target29129/integrity-recount.json)

The review used calibrated original board artwork, UICFB PDF page 4 and saved v2 terrain predictions matched by canonical key. A second transport reading found nine additional corroborated links and returned eleven of this pass's transport signoffs to the queue where crossings were ambiguous or disagreed with an earlier verified opposite record. The reviewed terrain and map details for those targets remain saved. [Transport recheck](../map_batches/campaign-review-20261203-target29129-route_second_read.json) [Current queue](verification-queue.json)

## Checkpoint at 28,129

The latest December 3 pass reached **28,129 of 34,302** canonical playable hexes verified for terrain, map details and transport, up **1,000** from 27,129. The separate totals are **28,597** terrain, **28,145** map details and **29,821** transport. [Integrity recount](../audits/map_vision_pilot/target28129/integrity-recount.json)

The review used the calibrated original board artwork and UICFB PDF page 4. The saved v2 whole-hex predictions were consulted by canonical key as a second opinion. Follow-up review corrected five coastal terrain labels and two place names. Three uncertain shore readings returned to the queue with their transport verification preserved. Eight new port records received explicit `Unknown` values for facilities and anchorage so the editor could load them. [Current queue](verification-queue.json) [Transcription corrections](../map_batches/campaign-review-20261203-target28129-native_transcription_corrections.json)

The 49 focused map tests passed. Open Campaign loaded all eight boards offscreen and reproduced the saved counts. Interactive desktop verification remains pending. [Campaign smoke test](../audits/map_vision_pilot/target28129/live-campaign-smoke.json)

## Checkpoint at 27,129

The December 3 pass reached **27,129 of 34,302** canonical playable hexes verified for terrain, map details and transport. That is **1,000** more than the 26,129 starting checkpoint, including two independent editor approvals. The component totals are **27,609** terrain, **27,145** map details and **29,278** transport. [Integrity recount](../audits/map_vision_pilot/target27129/integrity-recount.json)

The pass used calibrated original board artwork and UICFB PDF page 4. It restored 13 earlier approvals after checking intervening editor changes against their saved baseline. It preserved those editor changes and left ambiguous artwork pending in the [current queue](verification-queue.json). The 49 focused map tests passed, and Open Campaign loaded all eight boards and reproduced the saved totals offscreen. Interactive desktop verification remains pending. [Campaign smoke test](../audits/map_vision_pilot/target27129/live-campaign-smoke.json)

The last 18 terrain reviews used the saved v2 predictions as a second opinion. All 18 were deferred by the model. The predicted labels matched the native reading in 11 cases, and the artwork determined the saved labels for all 18. The v2 held-out Map 8 evaluation reported 98.7% exact terrain-label accuracy on 150 predictions that met the 0.85 cutoff, covering 7.2% of the 2,095 evaluation hexes. [Final review receipt](../map_batches/campaign-review-20261203-target27129-native_verified_legacy_absences_v2_second_opinion.json) [Saved v2 metrics](../audits/hex_verifier/v2/metrics.json)

## Checkpoint at 26,129

The save at this checkpoint had **26,129 of 34,302** canonical playable hexes Verified for terrain, map details and transport. The pass added **29** from the recounted **26,100** baseline, with **971** remaining toward its **27,100** target. The saved component totals were **26,632** terrain, **26,145** map details and **29,244** transport.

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
