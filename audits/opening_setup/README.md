# Standalone historical June II 1941 opening

**File → Open 1941 Eastern Front Campaign** starts guided setup. Each step places the verified fixed counters automatically. Use **Game → Opening Setup Review** to resume or inspect results, **Show on Map** to locate a counter, and **Opening Bases and Ports** to inspect occupants or make a scheduled location choice. Green hexes accept a click, red hexes report a prohibition, and hatching identifies missing evidence. Campaign saves retain the current step, confirmed counters, and dice results.

The setup follows At Starts v1.12 printed p1 / PDF p2 and the standalone national OBs. Confirm that Axis deployment is complete before the Soviet fortified-region step. For reviewed entries, the app applies the Soviet OB v1.7 location modifiers (printed p10 / PDF p11) and the v1.6 Success Table (printed/PDF p11), then records the resulting face or removal and one-quarter Infantry SRP. Opening weather follows the deployment steps.

The fortified-region step rolls Group A for Olonets and Kagul, and Group C for Mogilev-Podolskii (Soviet OB v1.7 printed pp11 and 18 / PDF pp12 and 19). Kagul uses the printed PF:1500 alias in the campaign grid. The Salmi fortified region awaits verified terrain for stacking with the opening airfield.

In the fixed Allied deployment step, select **153 Rifle Division** in **Opening Setup Review** and confirm the Kalino destination. The Soviet OB v1.7 printed p22 / PDF p23 lets the player choose whether it starts entrained. Choose **Yes** to start in rail transport or **No** to deploy on foot. The starting mode is saved with the division.

The opening roster preserves literal OB references alongside corroborated campaign coordinates. Kerch and Odessa deploy in the fortifications step at QE:1224 and PF:2303 (Soviet OB v1.7 printed p22 / PDF p23). The fixed Allied deployment places the reduced 55t Armour Division entrained at Chuguyev, shown as Chuhiv at QF:1320 on Map 8 (printed p19 / PDF p20).

The Allied naval step places nine Northern Fleet counters at the Polyarny Small Port. The Soviet OB v1.7 identifies the port as PH:2724 in the ground and coastal sections (printed pp10–11 / PDF pp11–12). The draft retains PH:2774 from the ship heading as the printed reference. The reduced Uragan Class-2, Shch Class-1 and M Class-1 flotillas use their reverse faces. The group uses 31/6 of the port's 6 basing SP (C16 p10).

The fixed Allied step places the 14th Rifle Division at Kilpyavr PH:2524 and the Level 3 airfield at Salmi PG:2632. The OB's respective printed references are PF:2524 (printed p10 / PDF p11) and PG:2652 (printed p13 / PDF p14). The northern deployment context and Map 2 confirm Kilpyavr, and the fortified-region list (printed p11 / PDF p12) and Map 5 confirm Salmi.

The fixed Allied step also places the 89th Rifle Division at Kursk QF:1032, 107th Altaisk at Kazan RG:1108 and 103m at Tskhinvali RE:0834 (Soviet OB v1.7 printed pp20 and 22 / PDF pp21 and 23). The Kirov 112th remains pending. The OB and installed front image both show 10–6, while the reviewed definition for stock `vassal:133:240725` also records AA 1. Confirm the physical face or correct the catalogue evidence before using that definition for play.

The Minsk PF:1443 group includes the 108th Rifle Division and I/8 anti-tank, 24 mortar and 33 engineer units. Uman PF:2215 receives the 216m Rifle Division alongside its two armour divisions (Soviet OB v1.7 printed pp15 and 17 / PDF pp16 and 18). The same printed p17 lists 19–16 15t at both Berdichev PF:1722 and Kalush PF:0418. Only the previously supported Kalush placement is in play pending a ruling on that duplicate.

Run `.venv/Scripts/python.exe -m audit_tools.opening_setup` for a read-only location audit. Automatic placement depends on explicit roster and counter-face evidence as well as the current map checks.

The approved quantities and deferrals are in `campaign-rulings-20261129.md`. The printed tally keeps the original three “1 x” lines and records two as the approved quantity on each. Lyuban’s 177th Rifle Division and Leningrad’s six NSPs remain pending.
