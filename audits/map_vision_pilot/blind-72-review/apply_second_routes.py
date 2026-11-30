"""Save separate, directly read route approvals in the second pass."""
from pathlib import Path
import sys


ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent / "blind-15197-review"))
import apply_ferry_corridors as workflow


if __name__ == "__main__":
    workflow.ROOT = ROOT
    workflow.BATCH_STEM = "campaign-review-20261128-target16197-"
    workflow.BACKUP_STEM = "before-target16197-"
    workflow.BACKUP_DATE = "20261128"
    workflow.main()
