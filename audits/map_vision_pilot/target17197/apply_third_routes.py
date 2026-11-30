"""Save artwork-reviewed routes with reciprocal endpoint checks."""
from pathlib import Path
import sys


ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent / "blind-15197-review"))
import apply_ferry_corridors as workflow


if __name__ == "__main__":
    workflow.ROOT = ROOT
    workflow.BATCH_STEM = "campaign-review-20261128-target17197-"
    workflow.BACKUP_STEM = "before-target17197-"
    workflow.BACKUP_DATE = "20261128"
    workflow.main()
