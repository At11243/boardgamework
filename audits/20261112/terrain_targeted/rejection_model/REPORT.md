# Target-versus-other terrain gate

## What changed

A new first step decides whether a crop looks suitable for the Clear/Steppe/Swamp detector. Crops outside that scope get **no terrain suggestion**, rather than a forced Clear label. The existing fine-symbol classifier is unchanged. Every accepted or rejected output still requires human review; nothing is written to live map terrain.

Your named annotations (including Salt Marsh, Hills, Mountain, Woods, Sea and Salt Lake) remain in the answer files. The gate learns from the explicit broad **Other** answer; it does not infer underlying terrain from place/road comments or reinterpret Salt Marsh as Swamp. The one Mixed Hills/Sea answer and other Mixed/Unsure answers are excluded rather than converted into a definite target class. Two Other entries with no subtype remain valid generic negative examples. Specific terrain names are not yet separate model output classes.

## Split and evidence

**Map 12 is now retired from independent testing and used to train this gate.** Its earlier frozen model, predictions, scores and report were left untouched. This training step uses 58 target and 50 Other examples from boards other than Map 9. It includes earlier assistant-reviewed target seeds, human-reviewed target labels, and human Other labels. This is not an entirely human-labeled training set.

Eight gate candidates were compared using training data only: two regularized linear models and weighted 3-/5-neighbor models, with broad color/texture features alone or combined with fine-symbol features. Standardization is fitted within each training fold. Validation holds out 600-pixel spatial blocks and excludes surrounding blocks on the same board; Map 9 never enters those fits. The selected gate uses **five nearby examples in broad color/texture feature space**, weighted by distance. It achieved 87.3% balanced recall over 108 spatial validation predictions. No new dependency or language was required: this remains NumPy/Python.

Map 9 is the **previously observed development benchmark**, not a fresh independent final test. Results on its 41 definite target/Other answers:

| Measure | Before gate | With gate |
| --- | --- | --- |
| Other examples sent for human review without a forced terrain | 0/17 | 12/17 |
| Other examples incorrectly accepted as target terrain | 17/17 | 5/17 |
| Target examples retained | 24/24 | 24/24 |
| Correct target suggestions | 23/24 | 23/24 |

Accepted suggestions are correct on **23/29 accepted examples (79.3%)** in this development set: the five remaining Other false accepts and one Steppe-to-Clear error matter. Across all 41 examples, 35 decisions are correct if a correct rejection counts as a correct decision. Neither figure is an all-map accuracy estimate.

Clear has only one target evaluation example, Steppe 21 and Swamp two. Rejection may behave differently for other board palettes, backgrounds and mixed terrain. The signed gate score is **not a correctness probability**. There is no 95%-confidence automatic verification.

## Remaining errors

See errors-01.png and metrics.json. Five Other false accepts remain at these stable keys:

- Map 9 / FB-QF / 37 / 5 → Clear
- Map 9 / FB-RF / 33 / 17 → Steppe
- Map 9 / FB-RF / 33 / 13 → Clear
- Map 9 / FB-RF / 41 / 29 → Clear
- Map 9 / FB-SF / 33 / 45 → Clear

Visual inspection shows relief, mixed edge/overlay appearances and lake specks among these cases. They remain unresolved failures; no new true terrain labels were inferred or substituted for your answers. There is also the earlier Steppe-to-Clear error at Map 9 / FB-RF / 13 / 17. The rejection gate does not fix that texture classification.

## Run and inspect

```powershell
.venv/Scripts/python.exe -m audit_tools.train_terrain_rejection
.venv/Scripts/python.exe -m unittest audit_tools.test_terrain_rejection audit_tools.test_terrain_symbols audit_tools.test_terrain_tools
```

Outputs are isolated here: metrics.json lists all development decisions and candidate comparisons; suggestions.json contains stable keys, optional terrain, rejection flags, signed scores and mandatory review flags; gate.npz stores fitted parameters and training keys. Generated model/image files remain local. The error sheet shows every remaining development failure.

Ten focused tests pass, including gate separation and parameter serialization, buffer/evaluation exclusion, refusal to fit without Other examples, fine-symbol filtering and temporary-file label persistence. Audit modules compile. Source hashes confirm all three user answer files, live map terrain and earlier frozen score/prediction artifacts are unchanged. No app integration, gameplay, roads/railways, or live bulk labeling was added; inference is exercised on the development crops only.

Next useful evidence is a previously untouched board with explicit Other and target classes, evaluated after freezing both stages. More labels are not required immediately to inspect this improvement. Do not tune further against these same 41 examples and then present them as an independent final evaluation.
