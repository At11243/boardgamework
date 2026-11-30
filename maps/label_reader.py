"""Read candidate names from the printed map using the local Windows OCR engine."""

from itertools import groupby
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt


def nearby_names(words, anchor, *, scale):
    """Rank short nearby OCR phrases and filter coordinates and numeric tags."""
    candidates = {}
    for _, line in groupby(words, key=lambda word: word["line"]):
        phrase = []
        for word in [*line, None]:
            if word is not None:
                text = word["text"].strip(".,:;!?")
                left_gap = (word["x"] - phrase[-1]["x"] - phrase[-1]["w"]) / scale if phrase else 0
                # Keep Unicode names and abbreviations. Numbers in this
                # artwork include hex references and port facility ratings.
                valid = any(c.isalpha() for c in text) and not any(c.isdigit() for c in text)
            else:
                valid, left_gap = False, 0
            if phrase and (not valid or left_gap > 11):
                name = " ".join(w["text"] for w in phrase).strip(".,:;!?")
                if "(" not in name:
                    name = name.rstrip(")").rstrip()
                x = (phrase[0]["x"] + phrase[-1]["x"] + phrase[-1]["w"]) / (2 * scale)
                y = (phrase[0]["y"] + phrase[0]["h"] / 2) / scale
                distance = math.hypot(x - anchor[0], y - anchor[1])
                if 3 <= sum(c.isalpha() for c in name) and len(name) <= 40 and distance <= 120:
                    if name not in candidates or distance < candidates[name]:
                        candidates[name] = distance
                phrase = []
            if valid:
                phrase.append(word)
    return sorted(candidates, key=candidates.get)[:6]


def read_map_names(crop, anchor):
    if sys.platform != "win32":
        raise RuntimeError("Printed-name recognition uses Windows OCR.")
    helper = Path(__file__).resolve().parents[1] / "audit_tools" / "ocr_artwork.ps1"
    scale = 3
    with TemporaryDirectory() as directory:
        root = Path(directory)
        image_path, jobs, output = (root / name for name in ("map.png", "jobs.json", "text.json"))
        enlarged = crop.scaled(crop.width() * scale, crop.height() * scale,
                               Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        if not enlarged.save(str(image_path)):
            raise RuntimeError("Could not prepare the map crop for OCR.")
        jobs.write_text(json.dumps([{"image": str(image_path), "output": str(output)}]), encoding="utf-8")
        try:
            command = "& {\n" + helper.read_text(encoding="utf-8-sig") + "\n} -Jobs $env:TSWW_OCR_JOBS"
            completed = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                env={**os.environ, "TSWW_OCR_JOBS": str(jobs)}, capture_output=True, timeout=15,
                creationflags=subprocess.CREATE_NO_WINDOW, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RuntimeError("Windows OCR could not run. Check the installed OCR languages.") from error
        if completed.returncode or not output.is_file():
            raise RuntimeError("Windows OCR could not read the crop. Check the installed OCR languages.")
        data = json.loads(output.read_text(encoding="utf-8-sig"))
    return nearby_names(data["words"], anchor, scale=scale)
