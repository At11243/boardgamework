"""Report disagreements between the artwork drafts for opposing physical sides."""
import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent / "blind-15197-review"))
from apply_sample_transport import editor_neighbor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", metavar="FILE", nargs="+", type=Path)
    args = parser.parse_args()
    by_edge = {}
    for file in args.files:
        draft = json.loads(file.read_bytes())
        manifest = json.loads((file.parent / draft["manifest"]).read_bytes())
        for sheet, panels in draft["sheets"].items():
            for number, read in panels.items():
                kind, sides, *_ = read
                key = tuple(manifest["sheets"][sheet][int(number) - 1]["key"])
                for side in range(6):
                    subtype = kind.get(str(side)) if isinstance(kind, dict) else kind
                    by_edge[key, side] = (subtype if str(side) in sides else None, sheet, number)
    for (key, side), reading in by_edge.items():
        opposite = editor_neighbor(key, side)
        if opposite and opposite > (key, side) and opposite in by_edge:
            next_reading = by_edge[opposite]
            if reading[0] != next_reading[0]:
                print(key, side, reading, opposite, next_reading)


if __name__ == "__main__":
    main()
