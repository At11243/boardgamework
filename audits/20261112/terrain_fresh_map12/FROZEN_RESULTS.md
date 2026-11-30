# Frozen Map 12 evaluation

All 36 answers saved: {'Other': 26, 'Steppe': 8, 'Swamp': 2}.

Frozen predictions match 10/10 target-class answers. This does not mean all-map accuracy: 26 explicit Other answers were forced into target classes by a model that cannot reject unfamiliar terrain.

| Human answer | Frozen prediction counts |
| --- | --- |
| Other | {'Clear': 23, 'Steppe': 3} |
| Steppe | {'Steppe': 8} |
| Swamp | {'Swamp': 2} |

No Clear examples; only two Swamp. Model-stratified challenge, not random map coverage. Frozen detector has no rejection class: all Other cases receive inappropriate target-class outputs. Salt Marsh remains outside Swamp; missing specific details were not inferred.

No retraining or label changes occurred. User reports some Salt Marsh examples; the broad Other answers do not identify their exact IDs. Optional detail fields now allow named terrain/combination annotations without altering broad labels automatically.

Reproduce: `.venv/Scripts/python.exe -m audit_tools.score_fresh_terrain`

Next priority: train and validate an out-of-scope/rejection mechanism using human-confirmed training examples of other terrain. Preserve Map 12 as evaluation for now; if its labels are later used to fit rejection, it must be retired as an independent test.
