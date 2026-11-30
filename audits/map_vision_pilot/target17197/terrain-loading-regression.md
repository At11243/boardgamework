# Campaign terrain loading regression

The startup dialog from `main.py` was **Terrain loading failed** and reported `Invalid waterway type.`. The first rejected record was Map 2 FB-PH (71, 57), side 2. The saved side was `{"border":"International Border"}`. Its waterway key was absent. Across 2,888 records the strict checks rejected 1,371 omitted waterway fields, 4,799 omitted navigation fields and 3,294 omitted border fields. The scan found zero explicitly invalid values in those three fields.

The side was written as a paired border endpoint in `campaign-review-20261128-target16197-river_branch_borders_ai.json`. Its before-values and recovery archive `mapping_backups/before-target16197-river_branch_borders_ai-20261128.zip` establish that the writer added only the border. The editor already represented omitted side controls as Unknown. The reader now uses that same default while validating explicit values and preserving the original sparse records.

The failed loader left zero terrain definitions in memory. The terrain review renderer paints an unreviewed red base and draws classified hexes over it. With no definitions, the red base was the only layer. The live campaign data was left intact during the repair.

The normal `MainWindow` startup and **Open Campaign** path succeeded offscreen. It loaded 34,676 terrain definitions, 11 excluded definitions, all eight boards and 2,948 playable transport strokes. Actual foreground rendering showed distinguishable verified and unreviewed states for terrain and transport. File fingerprints matched before and after the smoke test. Eighteen focused tests passed, including temporary sparse records and stale terrain and transport save attempts. Interactive desktop verification remains untested.

The [closing smoke test](live-campaign-smoke.json) repeated these checks against the final saved campaign. It loaded all eight boards, rendered 3,481 playable transport strokes and exercised verified terrain, unreviewed terrain, verified transport with links, verified transport without links and unreviewed transport. Both live fingerprints matched before and after. All 18 focused tests passed again.

Close any older failed window without saving and restart with `.venv/Scripts/python.exe main.py`. In the updated app, use **Reload Map Data** before saving if another session has updated the files.
