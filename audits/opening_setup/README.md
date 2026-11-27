# Barbarossa opening setup draft

In the app, open **Game → Opening Setup Review**. The review table shows the source page, printed location, map candidates by name and by reference, and the current match status. It reads the active map definitions each time it opens, so reopening after terrain edits refreshes the candidates.

The June II 1941 opening comes from the national OB opening sections. The At Starts booklet v1.12 gives the general setup sequence on printed p1 / PDF p2 and lists multiple modules. The draft uses the June II opening entries of the German OB v1.7 (printed p6 / PDF p7), Soviet OB v1.7 (printed pp9–10 / PDF pp10–11), and Western Allied OB v1.6 (printed p5 / PDF p6). The Axis Minor Nations OB also has nation-specific entry dates. The exact grand-campaign option set is still open.

Run `.venv/Scripts/python.exe -m audit_tools.opening_setup` to audit the first eight placements. The audit offers map candidates by printed reference and by settlement name, including unreviewed candidates to inspect. An entry with both needs agreement on a verified hex before it has a matched location. An optional, approximate, conflicting, or unresolved location stays in review. Location matches leave counter IDs, faces, and formation choices for separate confirmation. The audit creates no campaign placements.

The Soviet OB has a placement-sequence exception on printed p10 / PDF p11. The Axis finishes deploying before Soviet fortified region counters are rolled for. This remains a setup instruction to implement after the opening roster is assembled.
