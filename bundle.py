import os

output_file = "code_bundle.txt"
include_folders = {"counters", "maps", "game", "rules", "audit_tools", "tests"}
include_root_files = {
    "main.py",
    "rules.py",
    "requirements.txt",
    "PROJECT_CONTEXT.md",
    "MAP_REVIEW_STATUS.md",
    "COUNTER_REVIEW_STATUS.md",
    "REFERENCE_SOURCES.md",
    "RULES_IMPLEMENTATION_CHECKLIST.md",
}

with open(output_file, "w", encoding="utf-8") as out:
    for fname in sorted(include_root_files):
        if os.path.exists(fname):
            out.write(f"\n{'='*40}\nFILE: {fname}\n{'='*40}\n")
            with open(fname, "r", encoding="utf-8", errors="replace") as f:
                out.write(f.read()[:25000])

    for folder in sorted(include_folders):
        if not os.path.exists(folder):
            continue
        for root, _, files in os.walk(folder):
            for file in sorted(files):
                if file.endswith(".py"):
                    path = os.path.join(root, file)
                    out.write(f"\n{'='*40}\nFILE: {path}\n{'='*40}\n")
                    with open(
                        path, "r", encoding="utf-8", errors="replace"
                    ) as f:
                        out.write(f.read())

print("SUCCESS! Look for code_bundle.txt in your project folder.")