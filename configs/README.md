# Benchmark inputs

| File | What it controls | Used by |
| --- | --- | --- |
| [thaibench.jsonl](thaibench.jsonl) | IDs, dataset rows and checksums for 197 full pages | [Dataset verification](../thai_ocr/datasets.py) |
| [live_rotate.json](live_rotate.json) | Orientation, image sizes and recovery settings for document reads | [Readers](../thai_ocr/live.py) |
| [live_optimized.json](live_optimized.json) | Reader sizes and model settings for optimized accuracy runs | [Readers](../thai_ocr/live.py) |
| [merge.json](merge.json) | When to request larger images and how to combine readings | [Assembly](../thai_ocr/merge.py) |

The CLI checks the manifest and both live configuration files against SHA-256 digests in the linked Python modules. The `optimized-qwen4` option selects Qwen4 for both Qwen image sizes in `live.py`. The original model names in the JSON support historical comparisons.

Set provider credentials and the Token Factory endpoint in the environment or a private `.env` at the repository root.

## ThaiOCRBench

ThaiOCRBench by the SCB 10X Typhoon team (Nonesung et al., 2025). The [pinned dataset](https://huggingface.co/datasets/typhoon-ai/ThaiOCRBench/tree/ca610d1ab33059e721251137ab1f19f936b87648) is distributed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The manifest selects 197 full-page rows and adds checksums. Images and answer keys are downloaded separately.

## Reader settings

Token Factory needs access to `typhoon-ocr2-2b` for reliability and both `typhoon-ocr2-2b` and `qwen4-35b-a3b` for optimized accuracy. The original `registered` and `optimized` systems use `qwen3.8-27b-fp8`. Keep the explicit `--system` flag in the [four commands](../README.md) to run one system at a time.

The [readers](../thai_ocr/live.py) use [rotation and retry rules](../thai_ocr/live_rotate.py). Typhoon can rotate dense pages, change resolution and stitch overlapping halves. Gemini uses the initial orientation and allows one retry. [Optimized assembly](../thai_ocr/merge.py) starts with two reads, can request two larger reads and merges supported number lines.

Both documented Gemini commands specify `--gemini openrouter`. This requests Google-only routing and zero data retention, with provider fallback disabled. Omitting the flag selects the direct Google API and requires `GEMINI_API_KEY`.

## Request limits

For one round on your own PDFs, allow up to six requests per page for Typhoon and two for Gemini. For the 679-page WW set, those limits are 4,074 and 1,358. The recorded Typhoon run used an 800-call cap and made 690 calls. The [runner](../thai_ocr/runner.py) shares the cap across workers. Each invocation starts a fresh run.
