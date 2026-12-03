# Transport crossing model experiment

This local experiment compares the retained crossing CNN with an optional frozen DINO encoder. It predicts whether a physical hex edge contains a printed transport crossing. It reports misses, false alerts, and missed crossings at the same review workload. Results are for prioritizing visual review.

The script reads the frozen adjudicated corpus and checks each original board against its recorded SHA-256. It enforces the existing physical-edge and board split checks, then screens exact and coarsely quantized reflected crops that recur across split roles. The coarse screen catches some near-identical artwork. It does not detect every shifted or overlapping crop. Both models score the same surviving evaluation edges. Map 9 calibrates the empty-edge cutoff. Maps 8 and 11 are held out from training and have been used in prior development.

## Run locally

Run from the working project folder. Choose a new output directory for each run. The baseline needs only the existing project environment.

```powershell
.\.venv\Scripts\python.exe -B -m audit_tools.crossing_backbone_experiment --output tmp/crossing-baseline
```

For the paired experiment, use PyTorch, Transformers and Pillow, plus a local Transformers snapshot with `config.json` and safetensors weights. The initial candidate is [Meta's public DINOv2 Small](https://huggingface.co/facebook/dinov2-small). The script can also read a local [DINOv3 ViT](https://huggingface.co/facebook/dinov3-vits16-pretrain-lvd1689m) snapshot after you obtain access. It loads the snapshot locally and fits only the small classification head.

The temporary experiment setup on this desktop uses `tmp/vision-experiment-cuda` for PyTorch, `tmp/vision-experiment-hf` for the remaining dependencies, and `tmp/vision-experiment-dinov2-small` for the pinned public snapshot.

```powershell
$env:PYTHONPATH = "tmp/vision-experiment-cuda;tmp/vision-experiment-hf"
.\.venv\Scripts\python.exe -B -m audit_tools.crossing_backbone_experiment --output tmp/crossing-dino-context --model-dir tmp/vision-experiment-dinov2-small --device cuda
```

For a short CPU check, use `tmp/vision-experiment-deps` in place of the CUDA dependency directory and pass `--device cpu --smoke-per-class 24`. Small samples check the pipeline and are unsuitable for model selection. A separate run with `--encoder-view narrow` lets you compare the same encoder with and without the wider edge crop.

The report includes counts and predictions for the evaluation rows and hash provenance for the source and model files. Use its equal-workload comparison and per-board confusion counts to decide whether a challenger deserves a fresh blind review. Before changing the default model, repeat the comparison on new adjudicated edges with thresholds fixed in advance.

## November 29 desktop result

The RTX 3080 Ti ran the DINOv2 Small context experiment in about 27 minutes. After screening, the paired evaluation retained **5,057 edges**, including **714 crossings**. The wider DINO crop and the narrow CNN crop differ, so the comparison measures the combined workflow. A narrow DINO run would isolate the crop effect.

| Paired evaluation measure | Retained CNN | DINOv2 Small |
| --- | ---: | ---: |
| Crossings missed at the default decision boundary | 63 | 21 |
| False crossing alerts at the default boundary | 326 | 106 |
| Crossings outside the top 1,265 review suggestions | 43 | 9 |
| Crossings outside the top 2,529 review suggestions | 22 | 6 |
| Actual crossings incorrectly called empty at the calibrated cutoff | 12 | 2 |
| Correct empty calls at that cutoff | 1,449 | 709 |

The challenger ranked crossings better and made fewer wrong empty calls, with lower empty-call coverage at its calibrated cutoff. Treat this as development evidence from Maps 8 and 11. The run outputs are under `tmp/crossing-backbone-dino-context/`. The experiment leaves the campaign reviewer and its active model configuration unchanged.

## Use suggestions in live review

The optional preview samples pending transport edges from the refreshed campaign queue. It scores each physical edge once, including shared edges, and verifies the saved map and original board hashes. `--focus quiet` puts complete six-edge sets below the calibrated crossing cutoff first. `--focus crossings` puts the strongest predicted crossings first. Use `--board`, `--limit`, and `--offset` to choose a manageable batch.

```powershell
$env:PYTHONPATH = "tmp/vision-experiment-cuda;tmp/vision-experiment-hf"
.\.venv\Scripts\python.exe -B -m audit_tools.preview_dino_crossings --experiment tmp/crossing-backbone-dino-context --model-dir tmp/vision-experiment-dinov2-small --board "Map 12" --limit 48 --focus quiet --output tmp/dino-map12-pass.json
.\.venv\Scripts\python.exe -B rapid_map_reviewer.py --assisted-review
```

Select the same board and **Unfinished Terrain or Transport (Includes Water)**, then use **Load Model Suggestions** to open the JSON. The review shows suggested sides alongside the original artwork and leaves all DINO edges pending. Check all six sides, the terrain, and printed details before approving the applicable components. Generate a new preview after other mapping changes. The reviewer rejects DINO suggestions from an older map save.
