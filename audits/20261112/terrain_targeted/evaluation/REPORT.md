# Targeted batch evaluation

All 36 answers saved. New texture labels: {'Steppe': 26, 'Clear': 1, 'Swamp': 8, 'Unsure': 1}.
Background answers: {'Desert': 11, 'Unknown': 25}. These remain separate from texture; ambiguous color is not automatically resolved.

Training: 48 confirmed seed/human textures. Evaluation: 24 Map 9 target-class labels. The same evaluation examples were compared before and after adding new training labels: 14 correct before, 14 after.

| Class | Training | Evaluation | Correct | Recall | Precision |
| --- | --- | --- | --- | --- | --- |
| Clear | 7 | 1 | 0 | 0.0 | None |
| Steppe | 27 | 21 | 12 | 0.5714285714285714 | 0.9230769230769231 |
| Swamp | 14 | 2 | 2 | 1.0 | 0.18181818181818182 |

Fixed feature/centroid method; Map 9 excluded from fitting. Targeted, small, non-random evaluation. Other/Mixed/Unsure excluded from closed-set metrics; no deployment accuracy claim. Background is recorded separately, not a texture feature label.

The error contact sheets show raw model predictions, including cases where the suggestion mechanism abstains. They compare to human answers; they are not independent adjudication of those answers. See metrics.json for every result and the confusion matrix.

No live map labels or user answers changed. The fitted model is saved only beside this report. No background/desert classifier, neural model, or correction-time advantage is claimed.

Reproduce: `.venv/Scripts/python.exe -m audit_tools.evaluate_targeted_terrain`
