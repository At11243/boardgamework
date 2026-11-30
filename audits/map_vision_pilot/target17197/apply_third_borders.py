"""Save reviewed campaign details in a separate, backed-up pass."""
from pathlib import Path
from functools import cache
import sys


ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent / "blind-15197-review"))
import apply_coherent_borders as workflow
from prepare_legacy_land import historical_suggestions, matching_suggestion


@cache
def legacy_suggestions():
    return historical_suggestions()


def legacy_suggestion_check(key, props):
    return matching_suggestion(props, legacy_suggestions().get(key))


def legacy_side_check(key, props, side, field):
    reference = legacy_suggestions().get(key)
    if not reference or props.get("review_status") != "Suggested":
        return False
    existing = props.get("hexsides", {}).get(str(side), {})
    imported = reference.get("hexsides", {}).get(str(side), {})
    return existing == imported and existing.get(field) == "None"


if __name__ == "__main__":
    workflow.ROOT = ROOT
    workflow.SOURCE = "native_third_campaign_review_20261128"
    workflow.BATCH_STEM = "campaign-review-20261128-target17197-"
    workflow.BACKUP_STEM = "before-target17197-"
    workflow.main(legacy_suggestion_check=legacy_suggestion_check, legacy_side_check=legacy_side_check)
