# Vision benchmark results (spec 0005)

One JSON file per run of `scripts/vision_benchmark.py`: every case, the totals, the model id and
the date. `shared/vision_benchmark.passed_for(model)` reads this folder; quality_gate's edit-coherence
check on `VISION_PROVIDER=claude_code` runs only for a model with a passing file here.
