"""Print a read-only placement audit for the draft June II 1941 opening."""
import argparse
import json
from pathlib import Path

from rules.opening_setup import review_opening


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", type=Path, default=Path("audits/opening_setup/june_ii_1941.json"))
    args = parser.parse_args()
    opening = json.loads(args.draft.read_text(encoding="utf-8"))
    terrain = json.loads(Path("map_terrain.json").read_text(encoding="utf-8-sig"))
    print(json.dumps(review_opening(opening, terrain["hexes"]), indent=2))
