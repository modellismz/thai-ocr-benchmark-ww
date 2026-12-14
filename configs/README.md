# Benchmark inputs

| File | What it controls | Used by |
| --- | --- | --- |
| [thaibench.jsonl](thaibench.jsonl) | IDs, dataset rows and checksums for 197 full pages | [Dataset verification](../thai_ocr/datasets.py) |
| [live_rotate.json](live_rotate.json) | Orientation, image sizes and recovery settings for document reads | [Readers](../thai_ocr/live.py) |
| [live_optimized.json](live_optimized.json) | Reader sizes and model settings for optimized accuracy runs | [Readers](../thai_ocr/live.py) |
| [merge.json](merge.json) | When to request larger images and how to combine readings | [Assembly](../thai_ocr/merge.py) |

The CLI checks the manifest and both live configuration files against SHA-256 digests in the linked Python modules. The `optimized-qwen4` option selects Qwen4 for both Qwen image sizes in `live.py`. The original model names in the JSON support historical comparisons.

Set provider credentials and the Token Factory endpoint in the environment or a private `.env` at the repository root.
