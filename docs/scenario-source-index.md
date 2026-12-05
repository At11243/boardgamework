# Barbarossa scenario source index

## Grand Campaign · June II 1941

The standalone historical Grand Campaign is the first setup target. **File → Open 1941 Eastern Front Campaign** loads the eight tactical boards and starts guided deployment. The draft contains 822 opening rows, with 734 fixed targets, 27 fortified-region roll entries, three defined deployment choices, and 58 explicit unresolved entries. These counts describe the draft. Actual placement also depends on the selected face, geography, stacking, basing, and setup order. [Opening draft](../audits/opening_setup/june_ii_1941.json) · [Guided setup](../audits/opening_setup/README.md)

| Source | Edition | Grand Campaign locator |
| --- | --- | --- |
| [Barbarossa At Starts](../reference/orders_of_battle/FB%20AT%20STARTS%20PRINT.pdf) | v1.12 | Printed p. 1 / PDF p. 2 gives deployment order. |
| [Axis OB](../reference/orders_of_battle/Axis%20OB%20PRINT.pdf) | v1.7 | Opening printed p. 6 / PDF p. 7. General reinforcements start printed p. 17 / PDF p. 18. |
| [Soviet OB](../reference/orders_of_battle/Soviet%20OB%20Print%20v1.7.pdf) | v1.7 | Opening printed p. 9 / PDF p. 10. Fortified-region rolls printed p. 10 / PDF p. 11. General reinforcements start printed p. 23 / PDF p. 24. |
| [Axis Minor Nations OB](../reference/orders_of_battle/Axis%20Minor%20Nations%20PRINT.pdf) | v1.6 | Nation-specific sections start at printed pp. 3, 4, 8, 19, 23 and 38 / PDF pp. 4, 5, 9, 20, 24 and 39 for Bulgaria, Finland, Hungary, Italy, Romania and Slovakia, respectively. Apply the date and conditions in each national section. |
| [Western Allied OB](../reference/orders_of_battle/Western%20Allied%20OB%20PRINT.pdf) | v1.6 | British and US opening and first general reinforcements appear on printed p. 5 / PDF p. 6. Optional Arctic convoy modules are discussed on printed p. 4 / PDF p. 5. |
| [Axis replacement schedules](../reference/orders_of_battle/FB%20Axis%20Replacements.pdf) | AX-REP | Monthly replacement-point tables. PDF p. 1 begins German and other Axis schedules. |

The opening draft keeps the 177th Rifle Division's Lyuban location and the availability of six Leningrad NSPs pending. The 14th Rifle Division also has a printed-versus-artwork sector mismatch at Klipyavr. Preserve the approved Hungarian home-reserve placement and movement limits while checking the separate dated release orders. [Opening rulings](../audits/opening_setup/campaign-rulings-20261129.md) · [Draft and remaining placement evidence](../audits/opening_setup/june_ii_1941.json)

### First dated arrivals

Soviet OB v1.7, printed pp. 23–24 / PDF pp. 24–25, lists these under June II 1941 general reinforcements. Each cited face has a Verified catalog definition and an installed image. Each listed arrival hex has a terrain-verified saved surface. [Soviet OB](../reference/orders_of_battle/Soviet%20OB%20Print%20v1.7.pdf#page=25)

| Priority | Event | Printed destination and canonical hex | Catalog face | Review |
| --- | --- | --- | --- | --- |
| 1 | 20A Rifle Corps HQ arrives | Orel QF:0939, `Map 8 / FB-QF / 12 / 91` | `vassal:133:240245` front | Available in Grand Campaign Arrivals. |
| 1 | 28A Rifle Corps HQ arrives | Archangel QH:1301, `Map 5 / FB-QH / 20 / 95` | `vassal:133:240252` front | Available in Grand Campaign Arrivals. |
| 2 | 22A Rifle Corps HQ arrives | Sverdlovsk SG:0825, `Map 6 / FB-SG / 46 / 51` | `vassal:133:240247` front | Fixed site available in Grand Campaign Arrivals. Confirm the Siberian fallback conditions before offering alternate placement. |
| 2 | 24A Rifle Corps HQ arrives | Novolshimskoye SG:2915, `Map 6 / FB-SG / 56 / 72` | `vassal:133:240249` front | Fixed site available in Grand Campaign Arrivals. The same reference appears as Novoishimskoye in map data. The printed fallback permits a map-edge placement and a 50 rail MP deduction if space is an issue. |
| 3 | Remove DD Lenin and receive Static Battalion Lenin | Liepaja OG:1409, `Map 5 / FB-OG / 62 / 50` | Remove `vassal:133:241850`, place `vassal:133:241777` front | Available as one linked removal and receipt. The DD is matched to at-start entry `soviet-liepaja-lenin-refit`. |

After guided opening setup, use **Game → Grand Campaign Arrivals…** during the Soviet June II 1941 Initial Phase. Review destination supply and record its evidence. The published dates, fixed destinations, and counter faces follow the cited OB. The Lenin entry also checks that the original DD is present at Liepaja and that the static battalion fits in the ground stack. Completed entries follow Save/Open and undo/redo. [Grand Campaign arrivals](../game/grand_campaign_arrivals.py) · [Arrival supply review](../game/arrival_supply_dialog.py)

## Standalone scenarios

The following nine main headings are in **At Starts v1.12**. The Crimea group contains six individually playable scenarios. The Grand Campaign above uses the national OBs alongside the general deployment instructions. The local Kerch walkthrough and Radensk supply example are practice fixtures. [At Starts contents](../reference/orders_of_battle/FB%20AT%20STARTS%20PRINT.pdf#page=2) · [Kerch fixture](../data/kerch_movement_demo.json) · [Radensk fixture](../data/crimean_campaign_supply_example.json)

| No. | Heading | Printed pp. / PDF pp. | Setup relationship |
| --- | --- | --- | --- |
| 1 | Crimea Scenario (Discovery) Group | 14–24 / 15–25 | Six entries listed below. |
| 2 | From the Danube to the Don | 25–27 / 26–28 | Standalone short campaign with an option to link to the Crimean Campaign. |
| 3 | The Crimean Campaign | 28–32 / 29–33 | Full campaign with its own setup and arrivals. The reference to Scenario 9 on printed p. 14 points to this campaign under its actual heading. |
| 4 | Kalinin — the Northern Gateway to Moscow | 33–37 / 34–38 | A, Army Group Centre alone, starts on 33 / 34. B, Army Group Nord joins in, starts on 35 / 36. |
| 5 | Operation Mars: Nov 1942 | 38–42 / 39–43 | Standalone northern offensive. |
| 6 | Operation Uranus | 43–50 / 44–51 | Standalone southern offensive with the Little Saturn operation and optional variations. |
| 7 | November II 1942 | 51–75 / 52–76 | Links Mars and Uranus and adds the rest of the front, as described on 62 / 63. |
| 8 | Northern Finland 1941–1942 | 76–81 / 77–82 | Uses Map PH. Confirm the short end date. The introduction cites November I while the Axis and Soviet roster markers say December I and November II, respectively. |
| 9 | Fall Blau: The 1942 Campaign | 82–101 / 83–102 | Full June II 1942 setup. Optional naval play calls for rolling the national OBs forward. |

| Crimea discovery entry | Printed pp. / PDF pp. |
| --- | --- |
| A · The ‘Neck’ Taken | 14 / 15 |
| B · The Crimea Invaded | 15–16 / 16–17 |
| C · The First Assault on Sevastopol | 17–18 / 18–19 |
| D · The Soviet Amphibious Attack | 19–20 / 20–21 |
| E · Trappenjägd | 21–22 / 22–23 |
| F · The Final Assault on Sevastopol | 23–24 / 24–25 |

After the Grand Campaign, **The ‘Neck’ Taken** is a compact historical setup with 14 printed placement rows and no dated reinforcement list. Review the Romanian 8th Cavalry, Soviet 421st Rifle Division, and Coast Engineer faces against the printed ratings. The saved surfaces at alternative deployment hexes QE:0723 and QE:0922 also need review. **The Crimea Invaded** offers a first dated regional batch in Soviet October I 1941. The 172nd Rifle Division uses `vassal:133:240462` back at Simferopol QE:0422, and the 265th artillery uses `vassal:133:239212` front at Kerch QE:1224. Both faces and arrival terrain are verified. Confirm the repeated Axis October I 170th Infantry Division entry before scheduling it. [Discovery source](../reference/orders_of_battle/FB%20AT%20STARTS%20PRINT.pdf#page=15)

## Learning scenarios and optional standalone variant

| Entry | Printed pp. / PDF pp. | Setup dependency |
| --- | --- | --- |
| Learning 1 · Target Berlin | 2–4 / 3–5 | The text permits play without setting up the map. In-app play needs a way to represent the target, airbases, and AA. |
| Learning 2 · Stuka! | 5–6 / 6–7 | The text permits play without setting up the map. Small air roster and one AA defender. |
| Learning 3 · Panzers Los! | 7–9 / 8–10 | Generic steppe and river geometry with ground and air forces. |
| Learning 4 · The Battle of the Barents Sea | 10–13 / 11–14 | Uses any seven connected sea zones. In-app play needs reviewed zones and the convoy and escort rosters. |
| 10A · Rommel Goes East, The Small Solution | 102 / 103 | Standalone alternate Grand Campaign deployment and dated withdrawals. |

The Western Allied OB's optional Arctic convoy matrix is an external reference whose PDF is absent from the installed sources. The shipped Barents learning scenario supplies its own exercise setup. [Western Allied OB](../reference/orders_of_battle/Western%20Allied%20OB%20PRINT.pdf#page=5) · [Barents scenario](../reference/orders_of_battle/FB%20AT%20STARTS%20PRINT.pdf#page=11)

## Modules requiring additional titles

| At Starts module | Printed p. / PDF p. | Required external titles |
| --- | --- | --- |
| 11 · Hitler Goes East | 103 / 104 | Mare Nostrum. |
| 12 · Barbarossa Extreme | 105 / 106 | Mare Nostrum, Balkan Fury, and Blitzkrieg. |
| 13 · The Beginning of the End | 106 / 107 | Links several titles. The complete list starts on the opening page. |
| 14 · Enemies of the Blood Royal | 112 / 113 | Balkan Fury is required. Mare Nostrum is optional for the expanded campaign. |

[At Starts alternate modules](../reference/orders_of_battle/FB%20AT%20STARTS%20PRINT.pdf#page=103)
