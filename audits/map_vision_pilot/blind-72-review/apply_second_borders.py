"""Use the same bounded map-review save workflow for the second pass."""
from pathlib import Path
import sys


ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent / "blind-15197-review"))
import apply_coherent_borders as workflow


if __name__ == "__main__":
    workflow.ROOT = ROOT
    workflow.MANIFEST = ROOT / "second-singles-manifest.json"
    workflow.SOURCE = "native_second_campaign_review_20261128"
    workflow.BATCH_STEM = "campaign-review-20261128-target16197-"
    workflow.BACKUP_STEM = "before-target16197-"
    workflow.main()
