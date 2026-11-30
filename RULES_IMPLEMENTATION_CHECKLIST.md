# Rules implementation checklist

Prepared 2026-10-20. Source IDs and citation conventions are in [REFERENCE_SOURCES.md](REFERENCE_SOURCES.md). This checklist tracks the scope of gameplay implementation and the rules still requiring manual adjudication.

User-confirmed approach: R16a governs general rules. Declare all Combat Phase attacks before resolving any; resolve individually afterward. Retain fractions unless a mechanic specifies otherwise. Work through the rulebook in small slices of one or two features; do not implement a whole system in one pass. SRC-04 is a timing note, not an unresolved question. Source decisions are recorded, and campaign saves persist the selected rules profile.

## Checklist coverage snapshot

November 27 walkthrough check: the Kerch demo exercised movement, HQ hold, losses, pursuit and the next player's Initial Phase. C02 retains open factor adjustments. C03 records player rulings for ambiguous chart columns, and C05 stages every ground CRT result.

This snapshot uses the 54 numbered backlog items below. It gives each item one slot, so it measures coverage of this checklist. A slot for a source registry and a slot for naval combat have very different effort.

- Implemented to the listed scope (13): F01, F02, F04, P01, P05, M01, M04, M05, M09, L03, C01, C03, C05.
- Practical but partial implementation (22): F03, F05, F06, P02, P03, P04, P06, P08, G01, G02, M02, M03, M07, M08, L01, L02, L04, L05, L06, C02, C04, D05.
- Manual, reminder-only, or without gameplay automation (19): remaining IDs. A phase entry or a manual result record alone does not qualify as partial rules enforcement.

That is 24% complete under the strict scope, 65% with some implementation. This is a count of labeled checklist items, with no weighting for effort. Movement history now preserves the stepped route and costs for newly confirmed moves. The direct Continental supply preview requires player confirmation. Counter supply records drive movement, ZOI and some combat calculations while automatic determination remains open. Guided Opening Setup Review places 705 reviewed fixed counters at their scheduled steps and supports the 7th Army HQ and Schwabenland location decisions. It records the Success Table for twelve reviewed Soviet fortified regions after Axis deployment and determines opening weather after deployment. Further URs, regional deployments, and other unresolved setup entries require review.

## Hex ownership checkpoint

R16a 2.G.3–5, printed p9 / PDF p11, and 7.H.2.a–b, printed p45 / PDF p47, now have a campaign-side ownership slice. Hex Stack exposes manual starting ownership, and supported regular ground types can claim verified land through qualifying occupation. Smaller qualifying forces control a hex while present. Confirmed routes group durable ownership changes and movement spending in one undoable action. R16a 7.D.2.c.i Administrative routes check known friendly owner sides at both ends of each step.

The Borders menu can edit shared printed international hexsides and assign starting nationality to a confirmed, enclosed region of verified land. Starting nationality is a map setup field. Scenario-side ownership remains a separate campaign field.

R16a 7.D.2.b.i and c.i–iii, printed p39 / PDF p41, provide Operational entry and Administrative restrictions. Operational entry into EZOI requires a verified friendly non-support unit of at least 1 SP, and the existing EZOI charges still apply. Administrative movement checks friendly ownership and enemy-force adjacency at both ends, excludes verified partisans from that adjacency check, and suppresses the moving unit's ZOI in the current movement window. Rules 7.H.2.c-f transfers, political exceptions, and ownership transfers at a nation level remain open.

## Current baseline

| Capability | Current status | What remains manual |
|---|---|---|
| Hex/map geometry and terrain/transport entry | Implemented tools; data still being reviewed | Completeness/correctness of each hex, boundary and connection |
| Counter identification and ratings | Manual editor with completeness checks | Printed-rating interpretation, rule classifications, national exceptions; a Verified record is not proof of implemented rules |
| Placement and stack inspection | Implemented mechanics | Setup legality, stacking-point limits, ownership and side restrictions |
| Face flipping, including generated blank reverses | Implemented mechanics using reviewed assignments | Whether/when the change is legal and what it means; not every alternate is reduced strength |
| Movement | Implemented manual relocation | Path, MP spending, terrain/ZOI, supply and phase legality |
| History and Undo/Redo | Implemented for place/flip/move | Rule-related costs/effects, dice, resources, phases and explanations are not recorded yet |
| Turn/phase, weather, supply, combat, administration, victory | Not implemented | All gameplay determinations |
| Dice (Rule 2.C.1) | Implemented in `rules/dice.py` through `DiceService`; Game > Roll Dice; automatic/manual human rolls, automatic AI API | Mechanics requesting the appropriate roll and any special interpretation/modifier; animation deferred |
| Attack-result recording | Validated backend/history scaffolding only | Attack declaration, combat calculation/effects, combat interface, AAR generation |
| Side/team setup | Local setup UI, nation lists/assignments, placed-counter balancing and persistence implemented | Date-dependent allegiance, neutrality/defection rules, counter-action permissions, AI opponents and network/PBEM transport |

## Deferred during front-to-back review

Recorded 2026-10-20: defer the data-dependent applications below, while retaining the implemented side/player setup. Deferred means not implemented and still handled manually, not omitted from the game. Revisit when the relevant data and dependent systems are ready; the entire map/catalog need not be finished if a particular rule's required subset is verified.

| Rule (R16a) | Status | Prerequisites / revisit trigger |
|---|---|---|
| 2.E Initiative, printed p8 / PDF p10 | Guided review | Standard campaign date windows and location lists are enforced. Unique verified settlements use campaign ownership. Missing locations, group conditions and scenario scope require player evidence. |
| 2.F opening allegiance/defection, printed p9 / PDF p11 | Partial: editable setup exists; automatic changes deferred | Dated national political rules, events and applicable starting-state data. Setup choices are not automatic political rulings. |
| 2.F.1 National boundaries | Deferred | Verified national-boundary mapping and dated module/P&E exceptions. |
| 2.F.2 Seat of government | Deferred | Identified government markers, campaign location/status tracking and relevant political effects. |
| 2.F.3 Neutral nations | Deferred legality enforcement | Verified territorial affiliation, dated permissions/P&E and OB exceptions; movement, retreat and air-overflight validation. Neutral setup entries alone do not enforce these rules. |
| 2.F.4 National contingents | Deferred combat effects | Explicit reviewed contingent affiliation (separate from nationality and player ownership), national exceptions and combat factor calculations. |
| 2.F.5 Unreliability | Deferred | Reviewed OB/P&E unreliability flags, Success Table transcription/validation and combat modifier pipeline. General dice rolling alone does not implement this check. |
| 2.F.6 Garrisons | Deferred | National OB/OA requirements, off-map force records, activation events, initial-phase timing and any selected fog-of-war rules. |

Continue reviewing the next section without coding around these missing inputs. Mark further dependent rules as deferred individually, with the same source/prerequisite detail. Do not infer that Section 2.G ownership/control is ready merely because map geometry exists.

## Completion contract for every rule slice

- [ ] Identify the exact edition, rule/subrule, printed page, PDF page, chart page and applicable footnotes.
- [ ] Read the entire relevant passage and visually inspect each table/icon before transcription.
- [ ] List dependencies, national exceptions, optional settings and unresolved source conflicts. Do not silently merge editions.
- [ ] Define required inputs and return `insufficient information` when required metadata, mapping or state is unknown. Zero is a value, N/A is explicit, blank is unknown.
- [ ] Implement calculations and legality in Python independent of PySide6 widgets. Keep definitions separate from mutable instances and campaign state.
- [ ] Return a result with explanation, inputs, modifier breakdown, source locators, and unresolved/manual checks.
- [ ] Test normal examples, boundaries, exceptions, unknown inputs, cumulative effects and rounding. Derive examples from identified rules rather than merely mirroring implementation.
- [ ] Persist new state atomically; retain unknown fields, existing backup behavior and older-save compatibility. Use temporary test data.
- [ ] Make related state/resource changes one reversible history action where appropriate. Record dice outcomes so redo does not reroll.
- [ ] Expose only the controls needed to use the implemented behavior. Label manual checks honestly and give concrete manual tests.

## 0. Sources and foundations (first)

| ID | Work item | Source / dependency | Acceptance target |
|---|---|---|---|
| F01 | [ ] Record a governing rules profile and explicit source overrides | SRC-01/SRC-02; R16a 2.L p12 / PDF p14 | Edition/options saved with campaign; unresolved contradictions remain visible |
| F02 | [ ] Source locator and decision-result structures | Source inventory and completion contract | Calculations distinguish allowed, prohibited, insufficient information, and manual-only checks |
| F03 | [ ] Exact fractions, cumulative modifiers and rule-specific rounding | R16a 2.A-C p8 / PDF p10 | Fractions retained by default; pursuit-specific floor tested separately; no global integer rounding |
| F04 | [x] D10, percentile and recorded randomness | R16a 2.C.1 p8 / PDF p10; `rules/dice.py`, `test_rules.py`, `test_counter_mechanics.py` | 1D10, explicit 2D10 sum, percentile; automatic/manual human entry, automatic AI; persisted raw faces/results; redo never rerolls. Automated checks passed; physical-game UI still needs manual verification. No chart-specific overrides implemented. |
| F05 | [ ] Side/nation/contingent, date, ownership and unit classification model (partial: local side/team setup implemented) | R16a 2.D-H pp8-10 / PDF pp10-12; 5.A pp25-27 / PDF pp27-29; UIC pp1,3 | `rules/sides.py`, `game/player_setup_dialog.py`: human 1×1 default; AI setup restricted to 1×1; asymmetric teams, manual assignments and placed-instance balancing. No filename inference. Allegiance/date/contingent rules and permission enforcement remain manual. |
| F06 | [ ] Optional-rule registry and dependencies | R16a contents and optional-rule passages below | Explicit recorded settings; do not enable options accidentally by importing a table |

## 1. Turn sequence and guided play

Anchor: R16a Rule 6 printed pp34-35 / PDF pp36-37; comparison R16 pp35-36 / PDF pp37-38; C16 p1. Follow the recorded SRC-02 interpretation: all attacks declared before individual resolution. The first implementation can track phases/reminders while dependent computations remain explicitly manual.

- [x] **P01 Calendar and initiative:** the applicable Game Turn start opens Review Initiative after weather. Listed locations show verified campaign ownership when available, with player rulings for scope and missing evidence. A known ownership shortfall requires a roll. Any remaining evidence needed for a no-roll finding must be resolved before continuing. Results of 46–100 reverse the player order. History preserves the location findings and the roll or no-roll decision (R16a 6.1, printed p34 / PDF p36, and 2.E, printed p8 / PDF p10). The optional five-day sequence remains open.
- [ ] **P02 Initial phase:** Review Supply for Both Sides supports selected-counter and side-wide direct Continental traces. The player confirms successful routes, and the resulting General Supply status and route appear in Action History and survive undo, redo and reload. Blocked or incomplete traces leave status unresolved. A confirmed Overextended or Isolated finding applies the corresponding E/U marker. Carried E/U markers require reassessment, and pending collapse checks must be resolved before leaving this substep (R16a 6.3.a.i, printed p34 / PDF p36 and 15.I.1.c, printed p119 / PDF p121). Administration, air/naval assignments and LP/GSP expenditures remain open.
- [ ] **P03 Movement substeps/windows:** pre-movement airbase attacks and naval spotting, naval segments/cooperation, ground and transport activity, remaining air missions; 6.3.b. Capture timing qualifications and optional air-order randomisation.
- [ ] **P04 Combat substeps:** declarations lock when the player advances. The target needs a recorded result before leaving resolution, either an applied AH, AQ, DR, QR or HR result or a manually recorded outcome (R16a 6.3.c, printed p35 / PDF p37). Combat supply, CAS/carpet bombing/interceptions, isolation, NGS and other result effects remain partial or manual.
- [x] **P05 Reaction.** Verified non-phasing ground counters need General/Offensive Supply and player confirmation that they are un-isolated. The app checks enemy proximity and a player-selected cleared combat or recorded overrun hex three to seven hexes from the original start. The half allowance is rounded down and every step must approach the chosen target. The isolation confirmation, target and original start persist across move commits and reload. Applied Movement overruns register automatically. Players can also record a manually adjudicated overrun (R16a 6.3.d, printed p35 / PDF p37 and 7.C.2.h, printed p38 / PDF p40).
- [ ] **P06 Pursuit.** Confirmed supply drives the ground allowance, including the E1 one-hex cases and the Axis/Soviet semi-motorised armour exception (R16a 6.3.e, printed p35 / PDF p37, and 7.C.2.b, printed p38 / PDF p40). Eligible semi-motorised and bicycle units can select Road Pursuit for the higher movement allowance. Semi-motorised units need verified road or track links and bicycles need verified roads in Good weather (R16a 5.A.3.b and 7.G.5, printed pp25, 44 / PDF pp27, 46). Mode and spending persist within the window. Ground overruns and half allowance following an advance overrun are covered by M09. Naval procedures remain open.
- [ ] **P07 Air return and turn end:** basing/landing checks, replacement accounting, spotting-marker cleanup and next player turn; 6.3.f-g.
- [ ] **P08 Persistence/history:** save phase/substep, acting side, unresolved reminders and completed decisions; make phase transitions reversible without undoing unrelated mapping edits.

Acceptance examples: two player turns complete one game turn; weather occurs at game-turn boundary rather than twice; both sides can act in specified windows; a manual supply reminder cannot be represented as an automatically passed supply check.

## 2. Geography, climate and facilities

| ID | Work item | Rulebook anchor (R16a printed / PDF pages) | Charts / dependencies |
|---|---|---|---|
| G01 | [ ] Climate/weather, temperature, freezing, mud and Arctic effects | 3.A-C pp13-18 / pp15-20 | C16 pp29-31; date/weather-zone metadata, F04 |
| G02 | [ ] Terrain/hexside semantics and unit movement classes | 3.C p18 / p20; 5.A pp25-27 / pp27-29; 7.C-D pp37-38 / pp39-40 | UIC terrain key; C16 pp7-9; do not treat unknown terrain as clear |
| G03 | [ ] Fortifications and ownership/state | 4.A pp19-20 / pp21-22 | C16 p8; levels, damage, construction |
| G04 | [ ] Airbase, port/shipyard, RMY, oil and factory capacity/state | 4.B-F pp20-23 / pp22-25 | C16 pp9-10, 15; facility type, capacity and damage |

- [x] **G03 Field Fortifications (4.A.1).** View → Hex Stack → Field Fortifications builds Levels 1–4 in order, with at most two levels per hex per Game Turn. Verified Construction and Combat Engineers pool whole MPs in General Supply, Offensive Supply or E1. The app applies the German rate, C16 engineer-size scaling and the supported weather multipliers. Unresolved rates, optional freezing and other effects can be entered as reviewed construction evidence. Completed works apply immediately to the combat factor preview and overrun eligibility. The player reviews the other contributing defenses when applying the combined Level 4 cap. R16a 4.A.1/6, 14.B.1–3, and German P&E, printed pp19–20, 99, 148 / PDF pp21–22, 101, 150 and C16 printed/PDF pp8, 10.
  - Permanent enemy ownership removes field works through the same campaign action. Temporary control preserves them. Turn Sequence → Field Fortification Maintenance checks the owning Initial Phase. At least 1 friendly SP or an enemy ground force in General Supply within 25 hexes retains the works. Unknown evidence requires a ruling before advancing. Existing scenario works can be recorded with evidence. Distinct national special works, CDs, port forts and UR lifecycles remain separate.

## 3. Ground movement, stacking and ZOI

| ID | Work item | Rulebook anchor (R16a printed / PDF pages) | Charts / acceptance |
|---|---|---|---|
| M01 | [x] Explicit route and MP ledger | 7.A/C pp37-38 / pp39-40 | Done Move keeps the exact ordered path and step costs in the same undoable action as the counter, spending and ownership. The minimum-move entry shows MPs paid and the full cost. Legacy history remains readable. |
| M02 | [ ] Tactical, operational, administrative modes | 7.D pp38-39 / pp40-41 | C16 pp7-9; cannot silently combine incompatible movement modes |
| M03 | [ ] Terrain/hexside/road/weather cost evaluator | 7.C-F pp37-43 / pp39-45; 3.A-B | C16 pp7-9 incl. footnotes; prohibited/road-only distinct from high cost |
| M04 | [x] ZOI projection and entry/exit costs | 5.A.9 p26 / p28; 7.B/C pp37–38 / pp39–40 | Movement and direct Continental supply use shared ground projection and contest logic. Two Reduced projections on one side combine, equal projections give contested Reduced, and the greater projection negates the lesser. MSRs apply the relevant permission, friendly non-support SP thresholds and surcharge. Unverified projection evidence remains pending. Special ice artillery and national exceptions remain manual. |
| M05 | [x] Stacking points, limits and phase-end checks | 5.A.5–8 pp25–26 / pp27–28 | Transient passage is permitted. At the ground phase-end checks, known overstacking blocks advance, and unresolved stacks need explicit player confirmation with the hex and missing evidence recorded in Action History. C16 printed/PDF pp4,9. |
| M06 | [x] Rail, road, river and ferry transport | 7.F pp40–44 / pp42–46 | Road and track travel, rail condition and capacity, and four ferry types are playable. National exceptions and resolved engineering or naval effects use the rulings documented below. |
| M07 | [ ] Special-unit and ownership rules | 7.G-H pp44-45 / pp46-47; 5.A.3 p25 / p27 | Support-unit distinctions; semi-motorised, ski, mountain etc.; C16 pp17-18 |
| M08 | [ ] Reaction/pursuit eligibility and allowance | 7.C.2.h p38 / p40; 6.3.d–e p35 / p37 | Ground Reaction is covered under P05. Pursuit overruns and the open cases under P06 remain. |
| M09 | [x] Ground overruns | 7.E pp39–40 / pp41–42 | Resolve Ground Overrun checks terrain, crossings, stacking, supply, odds and MP costs in Movement, Pursuit, and combat advance. It stages rolls, losses, the defender's eligible pre-combat retreat, entry and ownership in one undoable action. Movement overruns can trigger Reaction, and advance overruns halve Pursuit. Airborne and national rulings remain player-adjudicated. C16 printed/PDF p11. |

Acceptance examples to derive and verify: zero-MP unit; exact remaining allowance; road-only terrain; river crossing; Arctic road exception; reduced versus full ZOI; phase-end overstacking versus passing through; unknown adjacent hex; movement on an alternate face with a different type.

- [x] **M06 Rail damage, repair and regauging slice.** Hex Stack → Railway Operations previews and moves a verified ground unit on a single gauge during the owning Movement Phase. C16 printed/PDF p9 gives costs of one rail point for high-capacity lines and four for low-capacity lines, and converts printed MA to rail points. Ground MPs, the current train, and unspent rail points are recorded in history. Detraining ends the trip. Apply R16a 7.F.2 and 7.G.7 (printed pp40–41, 44 / PDF pp42–43, 46).
  - Rail breaks affect all verified rail through the hex. Regauging applies to one reviewed line. A railway engineer repairs a break for ½ MP. Repairs and regauging become usable at the start of the next owning Player Turn. R16a 7.F.2.g, 14.B.3.f and 14.B.6 (printed pp41, 100–101 / PDF pp43, 102–103), and German P&E printed p148 / PDF p150. National authority, Rail HQ/RMY projects, alternate engineering procedures and MAP PDF p2 annual limits require player review.
  - Both direct Continental and rail-only terminal LOCs read the campaign rail state. Rail breaks retain the accompanying road under 7.F.3.e. Bridge rulings distinguish partial damage, a destroyed span still open to a LOC under 7.F.5.f, and a destroyed Soviet major-river bridge under 7.F.5.g.i (printed pp42–43 / PDF pp44–45). Engineer-assisted bridge supply remains a player ruling.
- [x] **M06 Military rail network capacity slice.** Railway Operations previews the origin, transit and destination networks, then books exact SP against the relevant C16 limits in the same undoable action as the move. Capacity is accounted per Game Turn. A continuous train pays each chargeable network once. A new train trip after detraining starts a new set of charges. R16a 7.F.2.d–f and 7.G.7, printed pp40–41 and 44 / PDF pp42–43 and 46, 14.B.6 printed p101 / PDF p103, and C16 printed/PDF p9.
  - **Network Review** records assignments for selected route hexes, access for the selected counter's nation, and any Game Turn capacity or prior-spending ruling. Unknown territory, captured networks and national exceptions require player evidence. Older current-turn trips without bookings require prior-spending reconciliation. Civilian diversion and automatic gains or losses from capture, RMY changes and other national exceptions are open. Continental supply traces read the rail condition and gauge without booking a train.
- [x] **M06 River and ferry transport slice.** **View → Hex Stack → River and Ferry Transport** supports open-water general and rail ferries and river general and rail ferries. Service Review links verified ports using printed ferry links or connected river hexsides. Missing navigability needs a ruling and a mapped break blocks passage. Movement or an LP/GSP stockpile transfer commits with its capacity booking. Open-water routes share 5 SP by side and theatre per Game Turn. River general routes share 4 SP per navigable stretch, adjusted for hits. A river rail ferry needs the same gauge and network across its ports, charges 1 MP across a minor river or 2 across a major river, and uses the rail ledger. Open-water port loading and offloading cost 1 MP each for moving ground units. R16a 7.F.6 and 9.J.2, 9.J.5.f (printed pp43–44, 66, 68 / PDF pp45–46, 68, 70) and C16 printed/PDF pp9 and 13.
  - Resolved attack results, NRPs already spent, permitted heavy equipment, shipyard survival and river rail recovery supply are player rulings. General ferry damage prevents transport and limits or closes Continental supply. A reviewed rail ferry may extend a rail-only LOC, and a reviewed open-water general ferry from a mainland LOC may start a recipient-port MSR (15.C.3.d, printed p116 / PDF p118). Continental traces preserve transport capacity. A damaged general ferry reports its supply ceiling for manual assessment. Naval interception and combat, overseas ferry supply and standalone River Flotilla/RSP operations remain adjacent checklist work.

## 4. Logistics (must inform final movement/combat results)

Anchor: R16a Rule 15 pp113-128 / PDF pp115-130; C16 pp2,14-15; SUP/SUP-QM. Diagrams are explanatory and cannot replace the numbered rules.

- [ ] **L01 Supply graph:** the direct Continental review uses verified terrain, crossings and transport to trace the six-point MSR from a designated LOC or a player-confirmed national source. The national-source report shows the low-rail, road and combined LOC budgets (R16a 15.C.1–3, printed p115 / PDF p117, 15.G.3, printed pp118–119 / PDF pp120–121, and C16 printed/PDF p14). Campaign ownership is checked separately from the player's confirmation of Friendly territory, national source eligibility and transport serviceability. The supported trace applies the M04 contest and SP negation checks. A separate LOS search can find an unlimited supported overland path (R16a 15.A.30, printed p114 / PDF p116). Special LOS paths, national source assignment and MSR/QMSR/RSR through extended logistics chains remain open.
  - [ ] **National source roster and campaign state.** Record each nation's qualifying home cities, capital, and scenario-specific P&E or OB/OA designations at setup. Preserve that roster through capture. Recalculate source availability when control of a listed city or friendly rail connectivity changes, and exclude conquered cities from the capturing nation's roster. Use R16a 15.Q.1 (printed p126 / PDF p128) and the applicable scenario rules. Cover capture, recapture, and a severed rail link in save and undo/redo checks.
- [ ] **L02 System profiles:** continental, overseas with QM, optional overseas without QM, and exceptions; 15.C-F. Keep alternative systems distinct (SRC-07).
- [x] **L03 Supply markers and collapse:** confirmed findings record E for overextension and U for isolation (15.G.1–2, printed p118 / PDF p120). Carried markers are reassessed each Initial Phase, retaining their phase colour and age across E↔U changes. Confirmed recovery clears the marker (15.H, printed p119 / PDF p121). Older exact grades retain their level and start phase tracking on first confirmation. Collapse records each required check, applies U2/U3 thresholds and the additional U3 roll modifier, and resolves reduction or elimination in the same undoable action. Verified city class, recorded capture and current weather supply evidence for the modifiers. Ownership since September I 1939 requires scenario evidence or a player ruling when the campaign cannot establish it (15.I.1.b–c, printed p119 / PDF p121). Replacement-point isolation under 15.H.1.b remains a separate combat-time check.
- [ ] **L04 Distribution.** Continental Supply and Spending checks the terminal's active OP face and traces a rail-only LOC from a player-confirmed national source before recording an HQ allocation or distribution (R16a 15.C.2 and 15.K.1, printed pp115 and 121 / PDF pp117 and 123). A separate site report checks for three rail exits to distinct verified rail yards or a qualifying city port on high-capacity rail. Existing OP terminals may remain if their site loses emplacement eligibility. The player confirms the source, elapsed emplacement time and HQ assignments. The app traces terminal → Army → Corps MSR legs using R16a 15.C.3 and 15.O-P (printed pp115 and 125-126 / PDF pp117 and 127-128) and C16 p14. At combat declaration a paid same-nation chain can distribute Offensive Supply to an eligible General Supply counter. Baseline capacities are three armies per terminal, four Corps HQs per Army HQ and four stacks per Corps HQ. Rail exceptions, moving terminals, Army Group HQ, QM and overseas systems remain open.
- [ ] **L05 Resource ledger:** exact location- and nation-based LP/GSP balances record confirmed receipts, thirds-to-GSP conversion, one-third LP Army allocations and direct GSP spending. Spending and recipient effects are undoable and persist together (R16a 15.S–T, printed p127 / PDF p129). Production, transport, stockpile capture and specialized naval/island spending remain open.
- [ ] **L06 Modifiers:** recorded statuses affect normal movement, ZOI and the base attack subtotal (R16a 15.I.1, printed p119 / PDF p121). The chart preview also offers General Supply rounding (15.J.2.c, printed p120 / PDF p122). Airbase capacity and the full combat factor pipeline remain open.

Acceptance examples: a broken transport link; a unit in range but isolated; distinct continental/overseas chain permissions; E/U change in the correct recurring initial phase; insufficient resource stock; unknown route metadata returns insufficient information.

## 5. Ground combat

Anchor: R16a Rule 10 pp73-80 / PDF pp75-82; C16 pp3-4,7-12,17-18; 5.A.10 p26 / PDF p28. SRC-02 is resolved by the recorded user interpretation.

- [x] **C01 Declaration and eligibility:** verified phasing ground counters can declare an adjacent enemy ground hex, with one target per attacking counter. The app checks ordinary terrain entry, the shared crossing and road-only combat entries before declaring. An artillery unit can support a separate eligible attack across an otherwise prohibited crossing. Missing evidence leaves the declaration pending (R16a 10.A, 10.C.1–3, printed p73 / PDF p75, and C16 printed/PDF pp7–8). The combat-mission obligations for CAS and carpet bombing remain with the air mission work.
- [ ] **C02 Factor pipeline:** the preview builds attack and defence subtotals from verified ratings and recorded supply, with supported terrain, weather, hexside and city adjustments (10.B.1–2/5 and 10.I, printed pp73 and 75 / PDF pp75 and 77; C16 pp7–8). It uses the strongest supported hexside DRM when all crossed sides are resolved and applies the recorded freezing DRM (3.A.8.b, printed p14 / PDF p16). CEV/BAI, national contingents, special units, settlements, fortifications, Going and unsupported crossings remain reviewable adjustments.
- [x] **C03 Odds selection and CRT:** the preview calculates the column and adjusted 1D10 row using chart limits of 1:4 to 9:1 and −4 to 15 (R16a 10.B.3–6, 10.C.6–8, printed p73 / PDF p75; C16 p3). It follows the written nearest-hundredth rule: 34/9 gives 3.78, although the example prints 3.77. Attacks subject to 15.J.2.c use the lower column. For non-exact defender-favored odds and zero-strength cases, the player chooses the column. History keeps the selected column, combat die, DRM, row and result with the resolution. The preview sends each ground CRT outcome to the staged resolution workflow. Manual outcome recording is available for player-adjudicated exceptions.
- [ ] **C04 Armour/AT/engineers and other special modifiers:** declared attack directions can contribute the +1 concentric modifier (10.K.1, printed p75 / PDF p77). Armour, AT, engineer and other modifiers remain manual (10.L-M; C16 pp10-12,17-18).
- [x] **C05 Results transaction:** All ground CRT outcomes can be staged and committed through Ground Combat Resolution. Elimination permits reviewed reduced faces where applicable. DA removes the defender without reductions or replacement credit. EX and HX apply their distinct tie rules and calculate the larger force's casualties from actual contributing SP lost. Required retreats, permitted advances, and ownership changes commit with casualties in one undoable action (R16a 10.D–G, printed pp73–75 / PDF pp75–77). Replacement evidence retains actual SP and known exclusions. The full Rule 16.A.3 pool calculation, overruns against remaining defenders, and national exceptions remain under their own rules.
- [ ] **C06 Airborne/special attacks and optional Going:** 10.N-O pp79-80 / PDF pp81-82; C16 pp9,11. Explicit option settings and air/transport prerequisites.

## 6. Air and naval systems

| ID | Work item | R16a printed / PDF pages | Chart navigation |
|---|---|---|---|
| A01 | [ ] Aircraft type/code abilities, readiness and basing | 5.B pp28-30 / pp30-32; 4.B p20 / p22 | C16 pp10,15,17-18,26-27 |
| A02 | [ ] Missions, range, interception, escort, transport and return | Rule 8 pp47-60 / pp49-62 | C16 pp26-27,32; Rule 6 timing; optional 8.E/I/J |
| A03 | [ ] Air-to-air combat | Rule 11 pp81-83 / pp83-85 | C16 pp5,12,26 |
| A04 | [ ] AA combat and mission effects | Rule 12 pp85-86 / pp87-88 | C16 p6; organic/positional/mobile/naval AA distinctions |
| N01 | [ ] Naval task groups, segments, movement, fuel, time at sea | Rule 9 pp61-71 / pp63-73; 5.C pp31-33 / pp33-35 | C16 pp19-26; multi-segment participation |
| N02 | [ ] Spotting, transport, amphibious operations, submarines | 9.I-L pp63-71 / pp65-73 | C16 pp19-21,25-26; ownership, ports, supply, fog of war |
| N03 | [ ] Naval combat, damage, repair, NGS, night/interception | Rule 13 pp87-97 / pp89-99 | C16 pp19-24,33; reconcile table values and optional 13.S. Opening setup records refit, repair, and work-up status. Later status changes remain manual. |

## 7. Special systems, administration, national rules and victory

- [ ] **S01 Breakdowns, engineering and repair/demolition:** 14.A-B pp99-102 / PDF pp101-104; C16 p10. Include construction state, MP/resource use and weather effects.
- [ ] **S02 Special forces, artillery HQ, transport/base units, partisans, river flotillas/RSPs and leaders:** 14.C-H/K pp102-110 / PDF pp104-112; C16 pp11,13,15,17-18. Opening river units have a separate five-unit stacking check. Standalone River Flotilla and RSP movement, transport missions and combat remain manual. The other systems still need their own tested slices.
- [ ] **S03 Optional systems:** fog of war (2.K), five-day variant (2.L), tactical rebasing (8.E), mid-course interception/AA (8.I-J), Going (10.O), naval interception (13.S), mines (14.I), fast attack squadrons (14.J), WMD (14.L), no-QM overseas supply (15.E), and optional air-order randomisation in Rule 6. Inventory may expand after detailed national-rule review; unsupported options must not silently operate.
- [ ] **D01 Administration:** Rule 16 pp131-135 / PDF pp133-137; C16 pp13,15,23; AX-REP and OB references when scheduled data is added.
  - Ground combat replacements and rebuilding are playable in **View → Turn Sequence → Initial Phase administration → Ground Replacements**. Review losses from earlier combat and overruns, post exact SRPs by nation, service, branch and theatre, and rebuild an eligible reduced or eliminated counter. Same-theatre Armour and Artillery donations use the theatre pool. Undo/redo and campaign reload replay postings, debits, donations and counter snapshots. R16a 16.A.2–3, printed pp131–132 / PDF pp133–134, and C16 printed/PDF p13.
  - Record player rulings for combat-time isolation, regular status, national rates and branch exceptions, optional quarter credit, mixed retreat losses, order-of-battle eligibility, and the replacement source and arrival conditions. DA excludes combat credit. C16 identifies the usual branch costs, with a reviewed cost required when the counter or chart evidence is incomplete. Scheduled production receipts, national-to-theatre shipments and the remaining air, naval and repair workflows are open.
- [ ] **D02 Political/economic and national exceptions:** Rule 17 pp137-167 / PDF pp139-169. Germany 17.C.4 begins p145 / PDF p147; USSR 17.C.10 begins p156 / PDF p158. National modifiers are dependencies of earlier systems, not permission to ignore them until the end.
- [ ] **D03 Strategic-map integration:** Rule 18 pp169-172 / PDF pp171-174; UIC strategic-map key. Track as a distinct subsystem; no tactical/strategic-scale conversions by assumption.
- [ ] **D04 Victory and surrender:** Rule 19 p173 / PDF p175; C16 pp34-35. Later take explicit game/scenario inputs; no scenario work is part of this phase.
- [ ] **D05 OB/appearance and setup data:** AX-OB/MIN-OB/SU-OB/WA-OB/START/AX-REP. Deferred per user direction; keep versioned source references ready for future imports and exceptions.

## Suggested first coding slice after this inspection

1. Per subsequent user direction, the first implemented slice is Rule 2.C.1 dice and result-recording scaffolding, rather than arithmetic helpers. Human auto/manual and AI automatic rolling are implemented; verify the basic UI manually next.
2. Fraction retention and mechanic-specific rounding remain policy for future calculations; do not add unused generic rounding code. Cumulative-effect helpers and each mechanic's rounding/tests can be introduced when calculations need them. No phase tracking or movement enforcement is part of the dice slice.
3. Continue concepts, classifications and geography in rulebook order, one or two features at a time, revisiting dependencies as needed. Later draft the Rule 6 phase specification and implement it in small slices rather than all of P01-P08 together.
4. Build ground movement and later systems with explicitly unavailable final rulings where required metadata or dependent rules are still missing. Continue logistics/stacking and combat dependencies before claiming complete movement legality.

The final interface redesign, scenario selection and computer opponents remain outside this backlog's immediate work. This file is the tracker to update as each rule slice is implemented; checking a row requires both implementation and validation evidence.
