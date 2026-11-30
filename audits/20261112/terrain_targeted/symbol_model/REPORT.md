# Fine-symbol model improvement

## Result

On the same 24 confirmed Clear/Steppe/Swamp development examples on Map 9:

| Human class | Examples | Original color/texture correct | New symbol model correct |
| --- | --- | --- | --- |
| Clear | 1 | 0 | 1 |
| Steppe | 21 | 12 | 20 |
| Swamp | 2 | 2 | 2 |
| Total | 24 | 14 (58.3%) | 23 (95.8%) |

**This is a development comparison, not an independent final accuracy estimate.** Map 9 results were already inspected before this change. A first symbol extractor achieved 20/24; its diagnostic images exposed anti-aliased road/text contamination, motivating the final halo filter. The final 23/24 therefore reflects development informed by this benchmark. Map 9 remains excluded from fitting, but that alone does not make it an untouched test set. A fresh board is needed before claiming generalization.

There are just one Clear and two Swamp development examples. Other, Mixed and Unsure examples are excluded from these closed-set metrics. No rejection test on forest/mountain/lakes or all-map precision is claimed. Background/desert answers remain separate; no desert model is implemented. No live terrain or human answers were changed, and no automatic verification is enabled.

## Implementation in Python

The new extractor works at native pixel resolution, inside the existing inset hex polygon. It isolates moderately dark olive ink, which includes the fine printed vegetation marks, rather than relying on whole-crop background color. Black text and roads can have olive-looking anti-aliased fringes: a two-pixel halo around genuinely dark cores suppresses those. Connected components join tiny one-pixel gaps and measure symbol width, height, ink area and density. Oversized components are excluded to reduce contamination by large patches. These fixed thresholds are prototype assumptions, not printed game rules.

All of this uses NumPy and the existing PySide6 image reader; no new dependency, language or downloaded model. Roads are treated as visual interference only. No road/rail connection labels or gameplay checks are implemented.

Three small classifiers were compared using the **48 training examples only**: standardized class centroids, weighted 3-neighbor and weighted 5-neighbor classifiers. Validation holds out 600-pixel spatial blocks and excludes neighboring blocks on the same board from each fit. All three achieved approximately 96.3% mean per-class recall over the 48 training validation predictions; the predefined ordering selects the simpler centroid model in a tie. Training contains assistant-reviewed seeds as well as human answers, so this validation is not wholly independent human evidence. The fixed final model was then benchmarked on Map 9. There are no augmented copies.

The remaining mismatch is stable key `['Map 9', 'FB-RF', 13, 17]`: human Steppe, model Clear. Original calibration-derived printed references are not substituted for stable keys, since some existing region references do not match printed numbers. Sparse marks, overprinting and other map palettes remain possible failure modes.

## Outputs and reproduction

```powershell
.venv/Scripts/python.exe -m audit_tools.improve_terrain
.venv/Scripts/python.exe -m unittest audit_tools.test_terrain_symbols audit_tools.test_terrain_tools
```

- `metrics.json`: all 24 predictions, comparison, confusion matrix and spatial-validation results.
- `model.npz`: fitted prototype parameters, training keys and feature names; generated locally, ignored by Git.
- `diagnostics-01.png` through `diagnostics-03.png`: every development crop, predicted/human classes, and extracted ink underneath. Generated locally, ignored by Git.

The tool hashes both human answer files and live terrain before/after its run. All matched. Six focused tests pass, including removal of a synthetic black road and its colored fringe, retention of a small olive mark within the mask, component extraction, classifier behavior and temporary-file answer persistence. Modules compile. No new user labels are needed immediately to inspect these results.

Next: freeze this detector, assess out-of-scope rejection, and evaluate a balanced, spatially separated set from a previously untouched board. More Steppe labels on the already inspected board should not be used to inflate the final performance claim. Do not promote suggestions based on the 95.8% development result or interpret it as per-hex confidence.
