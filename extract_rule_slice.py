import json
from pathlib import Path
import fitz  # PyMuPDF

# Extracts text from specific PDF pages into a tiny text file for the AI chat
SLICES = {
    "foundations_and_turn_sequence": [
        ("reference/rules/TSWW_PRODUCTON_RULES_V1_6a.pdf", [10, 11, 12, 14, 36, 37]),  # Rules 2 & 6 (PDF pages)
        ("reference/charts/TSWW GENERAL CHARTS v1.6.pdf", [1, 4]),  # Order of Play & Stacking/Pursuit
    ],
    "ground_movement_and_zoi": [
        ("reference/rules/TSWW_PRODUCTON_RULES_V1_6a.pdf", [27, 28, 29, 39, 40, 41, 42, 43, 44, 45, 46, 47]),  # Rules 5.A & 7
        ("reference/charts/TSWW GENERAL CHARTS v1.6.pdf", [7, 8, 9, 11]),  # Terrain Effects Chart & ZOI
    ],
    "weather_and_climate" : [
    ("reference/rules/TSWW_PRODUCTON_RULES_V1_6a.pdf", [15, 16, 17, 18, 19, 20]),  # Rule 3.A-C (printed pp13-18)
    ("reference/charts/TSWW GENERAL CHARTS v1.6.pdf", [29, 30, 31]),  # Weather Charts
    ],
}

output_lines = []
for slice_name, docs in SLICES.items():
    output_lines.append(f"\n{'='*50}\nSLICE: {slice_name}\n{'='*50}\n")
    for pdf_rel, pdf_pages in docs:
        path = Path(pdf_rel)
        if not path.is_file():
            output_lines.append(f"MISSING: {pdf_rel}\n")
            continue
        with fitz.open(path) as doc:
            for pno in pdf_pages:
                if 1 <= pno <= len(doc):
                    text = doc[pno - 1].get_text("text")
                    output_lines.append(f"\n--- {pdf_rel} | PDF Page {pno} (Printed p.{pno-2 if 'RULES' in pdf_rel else pno}) ---\n")
                    output_lines.append(text)

out_path = Path("rules_slice_text.txt")
out_path.write_text("\n".join(output_lines), encoding="utf-8")
print(f"Saved {out_path} ({out_path.stat().st_size / 1024:.1f} KB)")