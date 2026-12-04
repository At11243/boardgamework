# Local rules and reference sources

The October 20, 2026 inventory records 14 PDF files and 13 distinct SHA-256 hashes. The two UICFB copies had identical bytes. It records edition and page evidence for the topics inspected at that checkpoint.

On November 29, 2026, the supplied TSWW PDF archive restored eleven Barbarossa references, including **UIC**. The desktop now has all 13 unique PDFs at their canonical paths, with the recorded hashes verified. Use `reference/charts/UICFB.pdf` for the four-page Unit Identification and Terrain Key. The map review uses its PDF page 4, and the terrain motif extractor opens that exact path. See [the source artwork guide](docs/source-artwork.md) for board images, counter artwork, and generated motifs.

## Citation convention

`R16a 6.3.c.i, printed p35 / PDF p37` identifies the edition, rule, printed page and one-based PDF viewer page. Both rulebooks have two opening pages before printed page 1; cited body pages therefore have PDF page = printed page + 2. Page references must always include an edition: pagination differs between editions. `C16 p7` refers to the chart's printed page 7 and PDF page 7. UIC/supply diagram references use one-based PDF pages.

Page links below open the source file; the written locator is authoritative if a viewer ignores a page fragment.

## Inventory

| ID | Local source | PDF pages | Identification and intended use |
|---|---|---:|---|
| R16a | [TSWW_PRODUCTON_RULES_V1_6a.pdf](reference/rules/TSWW_PRODUCTON_RULES_V1_6a.pdf) | 182 | Cover/footer: v1.6a, copyright 2023. User-selected governing general rulebook. Other documents retain their own editions and require reconciliation where relevant. |
| R16 | [TSWW_PRODUCTON_RULES_V1_6_PRINT.pdf](reference/rules/TSWW_PRODUCTON_RULES_V1_6_PRINT.pdf) | 176 | Cover/footer: v1.6, copyright 2019. Comparison edition and original companion to the v1.6 charts. |
| C16 | [TSWW GENERAL CHARTS v1.6.pdf](reference/charts/TSWW%20GENERAL%20CHARTS%20v1.6.pdf) | 35 | Charts and rules both labelled v1.6, copyright 2019. Tables require visual transcription and reconciliation with the selected rule edition. |
| UIC | [charts/UICFB.pdf](reference/charts/UICFB.pdf) | 4 | Unit Identification Table, map/terrain identification, colour/service and strategic-map keys; copyright 2019. Images/icons are material to interpretation. |
| UIC-copy | [reference/UICFB.pdf](reference/UICFB.pdf) | 4 | Historical duplicate of UIC. Restore the copy under `reference/charts/` for current tools. |
| SUP | [Supply Picture Barbarossa.pdf](reference/charts/Supply%20Picture%20Barbarossa.pdf) | 10 | Explanatory supply diagrams: continental p1; extended/AGHQ p2; overseas with QM p3; optional rail p4; without QM p5; river p6; air p7; ferries p8; mixed chain p9; closing page p10. Supporting illustrations, not an independent rules edition. |
| SUP-QM | [Supply Picture Barbarossa - OS wth QM.pdf](reference/charts/Supply%20Picture%20Barbarossa%20-%20OS%20wth%20QM.pdf) | 1 | Separate overseas/QM diagram. Related to SUP p3, but not a byte-identical file and not assumed to be an exact content duplicate. |
| MAP | [Map Layout and Regauge file.pdf](reference/charts/Map%20Layout%20and%20Regauge%20file.pdf) | 2 | Map arrangement p1; German rail regauging map/notes p2. Inspect with transportation and national rules. |
| AX-OB | [Axis OB PRINT.pdf](reference/orders_of_battle/Axis%20OB%20PRINT.pdf) | 108 | Axis order of battle; cover copyright 2019. Setup/appearance and national exceptions, for later data work. |
| MIN-OB | [Axis Minor Nations PRINT.pdf](reference/orders_of_battle/Axis%20Minor%20Nations%20PRINT.pdf) | 41 | Axis minor-nation OB; cover copyright 2019. |
| SU-OB | [Soviet OB Print v1.7.pdf](reference/orders_of_battle/Soviet%20OB%20Print%20v1.7.pdf) | 85 | Soviet OB; filename says v1.7, cover copyright 2019. Filename version is not proof of compatibility with R16a. |
| WA-OB | [Western Allied OB PRINT.pdf](reference/orders_of_battle/Western%20Allied%20OB%20PRINT.pdf) | 50 | Western Allied OB; cover copyright 2019. |
| START | [FB AT STARTS PRINT.pdf](reference/orders_of_battle/FB%20AT%20STARTS%20PRINT.pdf) | 126 | At-start setups, copyright 2019. The project context records the reviewed steps in the June II opening. |
| AX-REP | [FB Axis Replacements.pdf](reference/orders_of_battle/FB%20Axis%20Replacements.pdf) | 8 | Replacement schedules. PDF p1 contains German and other Axis schedules. Use the rules checklist for the supported replacement workflow and its open cases. |

`reference_source_inventory.json` records the file hashes and page counts from this inspection.

## Edition comparison and decision register

User decisions recorded 2026-10-20: use R16a as the governing general rulebook; declare all attacks in the Combat Phase before resolving any, then calculate/resolve attacks individually; retain fractions unless the applicable mechanic explicitly specifies another method. These decisions are documented policy, not implemented gameplay checks. The user believes R16a shipped with the physical game; this provenance is unconfirmed, and page count alone does not establish authority.

| ID | Evidence | Consequence / disposition |
|---|---|---|
| SRC-01 | R16 cover/footer identifies v1.6/2019; R16a identifies v1.6a/2023. C16 p1 identifies v1.6/2019. | The user selected R16a for general rules, R16 for comparison, and C16 for the separately versioned tables. Campaign saves persist their rules profile. Full errata reconciliation remains open. |
| SRC-02 | C16 p1 Combat Phase describes individual attack declaration. R16 6.3.c.i printed p36 / PDF p38 and R16a 6.3.c.i printed p35 / PDF p37 instead require declaration of all attacks. | Resolved by user interpretation: declare all attacks in the Combat Phase before any attack results are calculated/resolved; then calculate and resolve attacks individually in the permitted order. User regards the chart as shorthand for individual resolution, not permission to declare additional attacks after seeing results. Preserve the wording discrepancy for traceability; no implementation blocker remains. |
| SRC-03 | R16 Rule 6 begins printed p35 / PDF p37; R16a begins p34 / PDF p36. Rule 15 begins R16 p109 / PDF p111 versus R16a p113 / PDF p115. | Never reuse an old page number as a citation for the new edition. This is confirmed pagination drift, not itself proof of a substantive rule change. |
| SRC-04 | R16a 6.3.b.iii.1, p34 / PDF p36 explicitly places airbase attacks and spotting ahead of other movement, despite naval/ground items appearing earlier in the numbered list. C16 p1 visually leads with those air tasks. | Implementation note, not a question or conflict: honour explicit pre-movement timing. A phase engine needs ordered substeps and interruption windows, not just seven flat labels. No user decision is required. |
| SRC-05 | R16a 2.A, p8 / PDF p10 retains fractions by default; 6.3.e, p35 / PDF p37 explicitly rounds pursuit allowance down. C16 p7 contains combined Going/combat/movement cells and road-only qualifications. | Confirmed by user: retain fractions by default; apply any explicitly specified mechanic-specific calculation/rounding method locally. No global rounding policy should override it. Transcribing only a trailing number from a terrain cell loses material restrictions. |
| SRC-06 | R16a Appendix 22.B, printed pp178-180 / PDF pp180-182 maps chart titles to chart pages; C16 pp17-18 rely on graphical unit icons and small qualifiers. | Use the appendix as a navigation aid, not proof that every v1.6 numeric value has been checked against v1.6a. Visually verify tables/icons/notes before creating machine-readable rules. |
| SRC-07 | SUP/SUP-QM explain alternative supply paths. R16a 15.C-E, printed pp115-117 / PDF pp117-119 distinguishes systems and an optional no-QM system. | Keep systems/options separate; do not combine permissions from different diagrams into one unrestricted supply graph. Detailed supply reconciliation remains future work. |

## Coastal-defense air suppression

The December 3, 2026 ruling applies the mission-specific procedures in R16a 8.G.2.m and 8.H.6.g, printed pp52 and 54 / PDF pp54 and 56. Operational bombing earns one hit per eight delivered points and strategic bombing earns one hit per sixteen delivered points. Every two hits on a battery in the same Player Turn suppress one level until that turn ends. The general procedure in 4.A.3.c, printed p20 / PDF p22, applies to another mission only if that mission explicitly authorizes CD suppression and has no specific procedure. The campaign applies the mission-specific rule to new records and replays the source and duration recorded in earlier saves.

## Facility rulings and questions for Tom

- **Small Port fuel transfer.** R16a 15.X.6.b.iii, printed p129 / PDF p131, permits fuel delivered by NSP at Small Ports. C16 p23 lists 20 FP with a Naval Magazine and 100 FP with a Naval Base or Dockyard. Interim Barbarossa ruling for a Small Port with no facility is to limit eligible refueling to the Fuel Points actually delivered and still available. Apply the chart where the facility is documented and retain unknown facility status when the evidence is incomplete. Ask Tom whether an additional transfer or storage limit applies to delivered fuel at a Small Port with no facility.

- **Question for Tom on destroyed ports.** C16 p15 gives 1D10 hits on 1–3, twice 1D10 hits on 4–7, intact on 8 and Destroyed on 9+. R16a 4.C.6, printed p22 / PDF p24, retains 10% capacity and targets co-located facilities separately. Section 14.B.3.f, printed p100 / PDF p102, allows repairs to damaged or destroyed facilities. It costs 8 MPs per port or shipyard hit. Port engineers pay 4 MPs per port hit under 14.B.5, printed p101 / PDF p103. What repair backlog does Destroyed create, when should capacity start to recover, and should co-located facilities take separate damage?
  - **3 × 1D10.** Creates 3–30 repair hits and overlaps the lower numeric results.
  - **20 + 1D10.** Creates 21–30 repair hits and always exceeds the maximum numeric result. Adopted as the interim Barbarossa rule. The app holds capacity at 10% until the Destroyed backlog is cleared. Ordinary damage already recorded at the port and facility damage still require their own repairs. Older saved rolls can retain their reviewed repair count.
  - **Printed basing capacity.** Gives 6, 12, 23 and 56 hits for Small through Great ports. A lower numeric result can give a Small or General Port a bigger backlog.
  - **Proposed alternative for Tom.** Apply the strategic-bombing ceiling to port damage from the entire capture-demolition table and set Destroyed to that ceiling. The thresholds for Small, General, Large and Great ports would be 9, 18, 34½ and 84 hits, or 9, 18, 34 and 84 when expressed as maximum whole hits. If all 20 hits from a doubled 10 were assigned to the port, a Small or General Port would reach its own ceiling and tie Destroyed. Confirm whether the ceiling applies after other inherited damage and whether naval facilities have separate ceilings when the player allocates the damage.
- **Confirmed interpretation of isolated factory output.** Under R16a 4.F.3, printed p23 / PDF p25, a replacement may spend matching production at its own hex or trace directly from the producing factory. The app uses the friendly overland LOS checks from 15.A.30, printed p114 / PDF p116, and records the path and amount when spending. This leg can be available while the national high-capacity rail connection is cut.

## Submarine questions for Tom

- **Intelligence contact duration after a change of station.** R16a 9.I.11 (printed p66 / PDF p68) explicitly gives the next Initial Phase deadline for ships and task groups, while 9.I.11.b says to mark a revealed SSF as spotted. The app uses the same deadline and keeps the mark if a surviving SSF changes station after reduction. It clears the mark upon return to port, removal or expiry. Confirm whether an offshore relocation should clear it sooner.

- **Paired reduced SSFs in different deployment modes.** R16a 9.I.8.b (printed p65 / PDF p67) grants one spotting roll and a one-zone radius. R16a 13.O.1.b and 13.O.5 (printed p92 / PDF p94) give a tender-based SSF its own radius and an Extended Range SSF +2 and an immediate convoy contact. Can a forward-base flotilla join a pair, and which spotting and immediate-contact rules apply when only one member is at Extended Range?
- **Paired reduced SSFs with different chart modifiers.** When two SSFs combine under R16a 9.I.8.b, which dated spotting modifier applies if their C16 nationality rows differ? Under R16a 13.O.6 and 13.K and C16 p23, should national or distance-based torpedo defects apply separately to each contributor's hits before summing them?

## Air defence questions for Tom

- **Mixed shore and ship AA.** R16a 12.A.1.b.iii and 12.E.1, printed pp85–86 / PDF pp87–88, support defensive fire in port. When the shore and ship batteries have different technical modifiers or radar eligibility, which modifier applies to the combined shot? The app combines reviewed batteries whose applicable modifiers agree and retains a player-reviewed total for the other cases.
- **Outbound overflight and payload.** Under R16a 8.J.4–5 and 12.D.1.c, printed pp56, 86 / PDF pp58, 88, what bombing payload does a step-reduced aircraft still carry to the target after some of its load falls on the overflight hex? For ground airlift, 8.M.2 (printed p59 / PDF p61) explicitly permits en-route AA. The app uses the optional 8.J contact procedure. When one ground counter is spread across a force and only some of its air lift is returned or lost, can the remaining aircraft deliver any part of the counter? How are ground losses or survivors assigned by AA result? Until ruled, the app aborts delivery if a carrier is affected and leaves the ground counter at departure for player casualty review.
- **Organic AA after reoccupation.** R16a 5.A.3.h, printed p25 / PDF p27, gives restoration at one point per Game Turn after friendly reoccupation. Does enemy capture by itself destroy the intrinsic guns, and is the first point restored on reoccupation or one Game Turn later? The app destroys the fixed guns when the ground result requires the defence to retreat or be eliminated. Other confirmed destruction is recorded separately. The first point is restored after one elapsed Game Turn following friendly reoccupation.
- **BAI duration.** R16a 8.G.2.i, printed pp51–52 / PDF pp53–54, gives a Player Turn for the CEV effect on a targeted HQ or Supply Terminal. Does that also define the lifetime of the general ground movement, rail, engineering, supply and ferry effects? The current land and sea-zone missions apply those effects for the launching Player Turn. Friendly-overlap adjudication remains open.
- **Sea weather and aerial torpedoes.** R16a 3.A.5.c, printed p13 / PDF p15, reduces a sea bombing weather penalty by one grade in the presence of a friendly NTG or coastal ground force. Its separate storm rule in 3.A.5.d.iv, printed p14 / PDF p16, halves torpedo factors, including air torpedoes. Does friendly presence mitigate this separate reduction? The current automated torpedo workflow applies the recorded Stormy reduction.
- **Port torpedo criticals.** R16a 8.L.3.b, printed p58 / PDF p60, doubles Code V torpedo hits in port and requires a critical roll. Rule 13.K.1.c, printed p90 / PDF p92, normally rolls per hull hit for non-capital targets. The app rolls one critical per doubled ordinary hit, including for BB and BC targets, then adds any critical damage. Confirm whether “automatically roll” instead means one roll for the whole attack or one per original hit.
- **Ship floatplane coverage.** R16a 13.P.1.a, printed p93 / PDF p95, gives a minimum two-SMA scouting cost and a modifier to all spotting rolls. Does the minimum permit a stationary group to launch spotters, and does the modifier follow an Extended Search into an adjacent unentered zone? The current sailing workflow applies the bonus in the entered zones covered by its recorded expenditure.

## Joint sailing questions for Tom

- **Sea contacts and shared icebreakers.** R16a 9.A.2 and 9.D.1.b (printed pp61-62 / PDF pp63-64) allow independent groups to sail together and pay distinct activity costs. The app pauses all groups at the first known surface group or convoy submarine patrol on the route for ordinary contact review. Confirm whether only the contacted group should stop. Can a single icebreaker support more than one independent group on the same departure under 3.B.5.b and 15.X.7.a?

## Escort/Support Group questions for Tom

- **Composition and depleted formations.** R16a 9.A.4.d (printed p61 / PDF p63) says 12 Escorts and permits a CVE. The current workflow uses 12 individual escort hulls plus the CVE. How should DEF/TBF counters representing multiple hulls count, particularly on reduced faces? Can unrelated ships replace losses while the group is at sea?
- **Consolidated modifiers.** R16a 9.A.4.d.i-iv uses averaged radar and HF/DF with rounding up. The preview rounds their averages up and lists the lowest reviewed fuel range multiplier. Should the optional CVE's radio modifiers be added as shown? With several groups attached to one convoy, does the +1 apply once per attack or once per contributing group? The shared naval ASW attack receives one +1 for now.
- **Surface damage and refit.** R16a 9.A.4.d.iii and vi use consolidated Protection, put the CVE behind the escort screen, and give groups immediate cycle times. How should pooled surface hits be assigned back to individual escorts? The current workflow records player-reviewed release of the affected ship on the prior turn. Confirm the required refit and reattachment procedure for each scheduled upgrade.

## Surface combat questions for Tom

- **Mixed fall-of-shot gunnery.** R16a 13.P.1.c (printed p93 / PDF p95) charges one extra SMA to ships using their floatplanes and gives +1 on the gunnery table. When only some ships in a pooled salvo use Code F spotting, does it modify the whole salvo, only those ships' contributions rolled separately, or neither? The current workflow resolves an individual ship's fire or a pool with matching spotting status.
- **Spotting for ships-in-port bombardment.** R16a 13.Q.4.a (printed p94 / PDF p96) allows a successful flight by a ship-borne Code C or F air counter, or the Code F warship alternative. Does the RN/USN/IJN restriction on the Gunnery Spotting air mission in 8.K.4.g (printed p58 / PDF p60) also apply to the air-counter flight under 13.Q.4.a? Does the six-zone limit apply to the warship alternative, and should the zone containing the friendly naval base count toward six? The current warship procedure applies the limit and counts both endpoint zones.
- **Aircraft sharing quarter-capacity carriers.** R16a 5.C.6.f (printed p33 / PDF p35) allows two quarter-capacity carriers to operate a squadron. R16a 13.M.3 (printed p91 / PDF p93) assigns a one-squadron loss on a failed Naval Success check after a carrier is hit. What happens to the shared squadron if one deck sinks or fails its check while its partner stays afloat? For an ordinary deck the app treats the owner's chosen squadron as the loss and removes aircraft still aboard a sunk carrier.
- **Damaged ships splitting off.** R16a 13.F.1.g (printed p88 / PDF p90) permits a split after a round. Confirm whether prior damage qualifies, whether undamaged ships from the same division may accompany the damage, and whether the new division inherits the original division's range and cover. The app accepts damage suffered in the just-completed round and carries the existing range and protection forward. It retains the withdrawal dependency between capital ships and escorts from that same division. Confirm how 13.F.1.d applies to independently assigned escorts and how an actively screening division may split.

## Victory and surrender questions for Tom

- R16a 19.B.1.e, printed p173 / PDF p175, transfers eligible hexes on the turn following surrender or armistice and transfers occupied hexes as loyalists leave. Rule 7.H.2.f, printed p45 / PDF p47, transfers the whole nation or colony two Game Turns after the last loyal regular ground unit leaves or is removed. For a recorded surrender, does the two-turn whole-territory rule add a final step to the following-turn transfer? The app uses the Rule 19 action for surrender or armistice and the Rule 7 review for exile.
- R16a 17.B.4.a, printed p138 / PDF p140, sends defecting naval forces in port to the captured-port procedure. Confirm which side receives prizes at a port whose ownership also changes during a defection, and whether the port owner before or after the national decision governs. The general Rule 19.B.1.d implementation already transfers a surrendered ship that reaches the reviewed captor port.

## Grand Campaign appearance questions for Tom

- **Liepaja Lenin.** Soviet OB v1.7, printed p. 14 / PDF p. 15 places DD Lenin at Liepaja in refit and repair. Printed p. 24 / PDF p. 25 orders removal of the DD and receipt of the static battalion in June II 1941. The app applies those changes together and leaves the entry pending if the DD is absent or no longer at Liepaja. Confirm whether the battalion can still appear if the DD was lost or Liepaja changed hands before the Soviet Initial Phase.

## Tactical Rebasing questions for Tom

- R16a 8.E.2.a–c, printed p. 49 / PDF p. 51, lists a friendly rail/LOC, a supplied permanent overseas airbase and a permanent airbase at least one Game Turn old. Are the rail and overseas supply clauses alternative eligibility routes, with the age requirement applying to both? Which phase allows the flight, and can a counter rebase after already flying an eligible mission earlier that Game Turn?
- R16a 8.E.2.f.vi, printed p. 49 / PDF p. 51, says to increase an adverse ACRT result one level and gives examples for one- and two-step losses. What is the intended escalation for a returned or aborted aircraft with no step loss? In 8.E.2.e.vi, does “vi.6” refer to this escalation alone?

## Inspection scope

Extracted searchable text from the local reference set; read rulebook contents/indexes, opening identification, arithmetic/dice concepts, ground-unit/stacking and movement material, order of play, and selected combat material. Surveyed chart page contents and supporting diagrams. Visually checked representative order-of-play, terrain, unit identification and supply pages, including the v1.6 combat declaration page. Inspected OB covers/openings for inventory, not every roster entry. This does not certify every rule, chart cell, national exception, OB entry, or cross-edition change.

For current implementation and manual rulings, see the [rules checklist](RULES_IMPLEMENTATION_CHECKLIST.md). Review optional-rule choices and numerical ambiguities when implementing their individual mechanics.

## Side-setup roster clarification

The user confirmed using the local UICFB as the correct reference rather than their other 2021 key. The local key has four pages: National Colour Identifiers on PDF p3 and Strategic Map Terrain Information on p4; no neutral roster is present. Setup groups service branches under their nations, keeps Inter Allied as a distinct control pool, and treats the Axis/Western Allied/Soviet headings as editable force-group defaults. These are not date-sensitive national war-entry rulings. Nation aliases are explicit matching conveniences, not rules assigning foreign contingents. Neutral nations remain manually addable. See PROJECT_CONTEXT.md for the implemented setup scope.


## Counter metadata layout clarification — 2026-10-30

UICFB PDF p2 and R16a 4.A.3.a.i-iv (printed p19 / PDF21) distinguish printed CD components: 3/2 has level 3 and long component 2; total short-range gunnery includes both components and is not calculated by the metadata editor. R16a describes CD levels 1–8, but VASSAL artwork includes higher values (for example Trondheim 18/2 and 22/5). Preserve the artwork values under the user's VASSAL-reference policy; flag this as a rule/artwork discrepancy for future gameplay implementation rather than imposing a cap.

R16a 5.C.2.e.ii-iii (printed p32 / PDF34) identifies SSF bottom-right values as patrol range and separately gives a combat speed. R16a 5.C.4 (printed p33 / PDF35) excludes both SSF and FAS from printed tactical-speed ratings. FAS bottom-right values remain literal metadata until their interpretation is established. UICFB PDF p2 states unprinted commander modifiers have no effect; metadata completeness does not require invented zero/N/A entries. These are editor/data-layout decisions, not implemented gameplay calculations. See [COUNTER_EDITOR_FORMAT_REVIEW.md](docs/archive/counter-reviews/COUNTER_EDITOR_FORMAT_REVIEW.md).
