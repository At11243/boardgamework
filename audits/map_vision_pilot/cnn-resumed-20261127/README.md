# November 27 CNN experiment

See [the full pass report](../../../docs/CNN_VERIFICATION_PASS_20261127.md) and
[checkpoint registry](model_registry.json) before selecting a model. The retained
suggestion candidates are `terrain/expanded/palette.npz` and this folder's
`expanded.npz`. The newer `next-training-labels-combined/expanded.npz`, wider-kernel
model and palette crossing prototype were measured regressions and were rejected.
None enables automatic verification or changes the app's reviewer defaults.

Saved mapping: **10,653 complete hexes**. This pass added 718 visually confirmed
hexes after reopening 41 previous detail reviews, for net +677 against the
initially reported 9,976. The 1,000 net-gain goal remains 323 away.

`verification_report.json`, `applied_visual_plan.json` and `final_integrity.json`
describe the exact saved changes and backup checks. `prior-review-border-audit.json`
documents the correction. Generated previews are not Verified data.

The training exports preserve component scope, board roles, original source
provenance and shared-edge deduplication. Their JSON/NPZ artifacts are frozen;
choose a fresh output directory for another experiment. The combined next-label
corpus retains both reviewed batches. Preserve the held-out boards and collect
hard positive route examples before attempting another automatic acceptance gate.
