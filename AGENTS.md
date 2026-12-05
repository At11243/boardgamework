# Development instructions

## Project orientation

- Campaign Wargame is a PySide6 companion. Start the campaign app with `main.py`; the active gameplay rules live in `rules/`. The counter editor and the map review tools are distinct workflows.
- Follow [the source artwork guide](docs/source-artwork.md) when restoring private files. Preserve the working v1.7g catalog IDs, and match supplemental artwork to the saved relative paths.
- Read `PROJECT_CONTEXT.md` for historical decisions and examples, `RULES_IMPLEMENTATION_CHECKLIST.md` for rules scope, and `REFERENCE_SOURCES.md` for governing editions. When reporting progress, verify historical counts against current saved records. Historical counter batch reports are under `docs/archive/counter-reviews/`.
- Keep campaign and walkthrough changes scoped to the feature requested. The Kerch walkthrough and the Crimean supply example are separate fixtures. Document any rehearsal assumptions and keep them local to the relevant preview or fixture.

- You may edit project code and run relevant local checks. Use `.venv/Scripts/python.exe`.
- Make focused, incremental changes, explain their purpose, and provide concrete manual tests. Development is collaborative; clear explanations matter while learning the rules.
- Preserve manually entered terrain, transport, and unit data, stable `type_id` identifiers, existing entries, and unknown fields.
- Use atomic saves and retain existing backup behavior.
- Do not rewrite reference PDFs, original artwork, or imported assets unless explicitly requested.
- Treat reference PDFs as sources. Cite page/rule numbers when implementing rules, and identify conflicting versions rather than silently choosing one.
- Distinguish implemented checks from rules still handled manually. Do not infer rules or ratings solely from filenames or assume mapped hexes/imported counters are verified.
- Blank ratings mean unknown; zero is a real value; N/A explicitly means not applicable. Alternate faces need not mean reduced strength. Older shared ground formats must load into both faces.
- Keep counter definitions separate from changing campaign-instance state. Generate blank reverses in code from stored color and front-image dimensions.
- Do not commit, push, or publish unless requested.
- Report what was tested and what remains untested. Automated persistence tests must use temporary data, never real saved definitions.
## Rules and data verification

- Keep terrain, map details, transport and whole-hex verification distinct. Count unique playable campaign hexes using canonical keys and state which components a total covers. Preserve manually verified records during automated review.
- Classifier predictions, OCR readings and matching suggestions are evidence for review. Use the applicable validation and deferral checks before writing a verified status. Report model/checkpoint-specific metrics with the evaluation split and class scope when available.
- Resolve supported combat results through the existing staged casualty, retreat, and history workflows. Keep rule choices with the player and leave unresolved conditions explicit.
- Run focused tests for the affected subsystem. Use targeted offscreen Qt checks for dialogs and temporary saves when verifying history behavior.
