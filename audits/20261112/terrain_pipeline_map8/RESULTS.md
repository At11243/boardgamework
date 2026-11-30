# Frozen Map 8 pipeline results

All 36 human answers saved. Frozen artifact fingerprints passed. Both model stages and predictions were fixed before these answers; no fitting/tuning was performed during scoring. Live map data and human answers were not changed.

Human answers: {'Other': 5, 'Steppe': 15, 'Clear': 6, 'Swamp': 5, 'Mixed': 5}.

## Results by sampling group

| Group | Total | Target textures | Correct target suggestions | Target sent to review | Other | Other sent to review | Mixed/Unsure |
| --- | --- | --- | --- | --- | --- | --- | --- |
| random_frame | 24 | 16 | 13 | 2 | 4 | 4 | 4 |
| challenge | 12 | 10 | 8 | 1 | 1 | 1 | 1 |
| all | 36 | 26 | 21 | 3 | 5 | 5 | 5 |

Overall, 23 suggestions were made, of which 21 matched the broad human labels (91.3%). Thirteen crops received no terrain suggestion and remain for manual review. Of those thirteen, three have target labels, five are Other, and five are Mixed. All five Mixed cases happened to be rejected; they are reported separately rather than silently treated as definite negatives.

The random-frame subset has 13 correct suggestions among 14 accepted; the targeted challenge subset has eight among nine. Neither the pooled 91.3% nor these small subset figures establish a per-hex confidence or automatic verification threshold.

## Per-class target results

| Human texture | Count | Correct suggestions | Sent to review | Wrong texture |
| --- | --- | --- | --- | --- |
| Clear | 6 | 6 | 0 | 0 |
| Steppe | 15 | 10 | 3 | 2 |
| Swamp | 5 | 5 | 0 | 0 |

## Saved-label consistency questions

The following broad/specific labels disagree. Preserve both as entered and ask for clarification; do not use these as new training truth until resolved. The primary numbers above use the broad label consistently with the pre-existing scoring protocol.

## Every target mismatch or rejection

| Question | Stable key | Human | Model |
| --- | --- | --- | --- |
| V012 | ['Map 8', 'FB-PF', 28, 64] | Steppe | Clear |
| V022 | ['Map 8', 'FB-PF', 49, 79] | Steppe | Review |
| V025 | ['Map 8', 'FB-QF', 49, 88] | Steppe | Review |
| V033 | ['Map 8', 'FB-QF', 10, 82] | Steppe | Clear |
| V034 | ['Map 8', 'FB-PF', 46, 76] | Steppe | Review |

See target-errors.png for the remaining mismatches/rejections and frozen_results.json for all 36 decisions. No terrain was automatically corrected.

## Practical conclusion

Suitable for a review-only pilot with explicit human Accept/Correct/Skip and no automatic Verified status or terrain saves. Not suitable for unattended mapping: Steppe still gets confused with Clear, and unfamiliar terrain still needs explicit human review. Keep the frozen Map 8 result intact if improving the model again; further tuning against this board turns it into development data.

The 24-example random-frame subset is a spatially thinned sample of the eligible grid, not every possible map hex. The other twelve are model-selected challenges. Four Other examples cannot establish rejection performance for all unsupported terrain; per-class sample sizes remain small. Salt Marsh is still distinct from Swamp; no background/desert detector or roads/railway check is implemented.

Reproduce: `.venv/Scripts/python.exe -m audit_tools.report_pipeline_validation`
