# Thai OCR benchmark

Run two checks independently. **Reliability** counts how often OCR returns usable text on your PDFs. **Accuracy** compares transcriptions with human references on 197 public ThaiOCRBench pages.

[Latest HTML report](reports/benchmark.html) · [Aggregate JSON](reports/baseline.json) · [Historical UC012.9 results](reports/uc0129.json)

## Choose a workflow

| Task | Start here |
| --- | --- |
| Check how often a PDF page returns text | [WW reliability commands](#reliability-on-your-pdfs) |
| Compare OCR against human transcriptions | [ThaiOCRBench accuracy commands](#accuracy-on-thaiocrbench) |
| Inspect the dataset and reader settings | [Configuration guide](configs/README.md) |
| Interpret the saved scores | [Results guide](reports/README.md) |

Run `make help` for a list of local commands. Before a live run, remove `--send` and check the printed OCR route and call budget. For the Gemini examples below, expect `OpenRouter (Google only)`.

## Setup

Use Python 3.9+ and Make. Live runs require macOS with PDFKit, osascript, sips and curl. No pip packages are needed. From the repository root, run the offline tests and open the report path printed by the demo.

```sh
make setup test demo
```

For live runs, create a private `.env` only if you need one. You can also use environment variables.

```sh
test -e .env || (umask 077 && cp .env.example .env)
chmod 600 .env
```

| Route | Required settings |
| --- | --- |
| Token Factory | Set `TOKEN_FACTORY_ENDPOINT` to the full HTTPS chat completions URL and set `TOKEN_FACTORY_API_KEY`. Reliability uses `typhoon-ocr2-2b`. Accuracy also requires image access to `qwen4-35b-a3b`. |
| Gemini 3.5 Flash-Lite via OpenRouter | Set **`OPENROUTER_API_KEY`**. Both Gemini commands below use `--gemini openrouter`. They request Google-only routing and zero data retention, with provider fallback disabled. |

**A direct Google Gemini key is unnecessary for these commands.** Omitting `--gemini openrouter` selects the direct Google API and requires `GEMINI_API_KEY`. Never put keys in commands or Git.

The commands below send page images and may incur charges. **Remove `--send` to preview** the page count and request budget. The cap limits calls, including retries. A repeat command starts a new run.

## Reliability on your PDFs

Replace `/path/to/ww` with a folder of approved PDFs. Use the same files for both runs. Only send private documents to services approved for those documents. These examples cover 679 pages. Adjust the cap for a different page count using the preview.

**Typhoon on Token Factory** runs one round with up to six calls per page. The recorded run used an 800-call cap and made 690 calls. The example allows the full retry budget.

```sh
python3 -m thai_ocr reliability /path/to/ww/*.pdf --system typhoon --rounds 1 --workers 16 --send --cap 4074
```

**Gemini Flash-Lite via OpenRouter** runs once with at most one retry per page.

```sh
python3 -m thai_ocr reliability /path/to/ww/*.pdf --system flash-lite --gemini openrouter --workers 16 --send --cap 1358
```

## Accuracy on ThaiOCRBench

Download the pinned public dataset once. This verifies image and reference checksums. The answer keys stay local. Both systems score the same 197 pages, including empty reads.

```sh
make download
```

**Typhoon + Qwen4 on Token Factory** uses the optimized pipeline. It reads each page twice and can request two larger images.

```sh
python3 -m thai_ocr accuracy --system optimized-qwen4 --workers 16 --send --cap 788
```

**Gemini Flash-Lite via OpenRouter** uses one read and at most one retry.

```sh
python3 -m thai_ocr accuracy --system flash-lite --gemini openrouter --workers 16 --send --cap 394
```

For a one-page pilot, replace `--workers 16` with `--limit 1 --workers 1` and use `--cap 4` for Qwen4 or `--cap 2` for Gemini. Keep `--system` explicit. The original `registered` and `optimized` systems require `qwen3.8-27b-fp8`. The default comparison still selects those systems and Gemini.

## Latest runs · 14 December 2026, evening in Bangkok

Each row represents one completed run with 16 workers. Both Gemini runs used OpenRouter. Token Factory costs were unmeasured.

### WW reliability

| System | First pass | Final | Reliability | Calls | Runtime | Cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Typhoon | 672 | 678/679 | 99.85% | 690 | 7m 58s | Unmeasured |
| Gemini Flash-Lite | 674 | 677/679 | 99.71% | 684 | 4m 15s | $1.55 |

### ThaiOCRBench accuracy

| System | Returned | Text accuracy | CER | Number recall | Missed / 2,900 | Calls | Runtime | Cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Typhoon + Qwen4 | 196/197 | 93.73% | 6.27% | 93.31% | 194 | 468 | 2m 51s | Unmeasured |
| Gemini Flash-Lite | 197/197 | 91.80% | 8.20% | 92.83% | 208 | 197 | 1m 28s | $0.33 |

The Typhoon-only WW result does not establish reliability for the two-model pipeline. The optimized rules were tuned on part of ThaiOCRBench. Check fresh documents before generalizing.

## Where results go

Each completed run prints a private `report.html` path under `~/.thai-ocr-benchmark/runs/`. The same directory contains `summary.json`. Keep raw runs private, including failed page IDs. Share only reviewed aggregates. The demo reads the saved snapshot without API calls. Live runs leave that snapshot unchanged.

To display one reliability summary alongside one accuracy summary, run the following command. It accepts one file per measure.

```sh
make report RELIABILITY="/path/to/reliability-run/summary.json" ACCURACY="/path/to/accuracy-run/summary.json"
```

## How it works

* [Input preparation](thai_ocr/datasets.py) verifies [the pinned full-page manifest](configs/thaibench.jsonl), renders pages locally and separates answer keys from model requests.
* [Readers](thai_ocr/live.py) use the [rotation and retry rules](thai_ocr/live_rotate.py). Typhoon can rotate dense pages, change resolution, suppress repetition and stitch overlapping halves. Gemini uses the initial orientation and at most one retry. Registered Qwen checks numbers without rewriting the Typhoon text. [Optimized assembly](thai_ocr/merge.py) starts with two reads, can request two larger reads and merges supported number lines.
* [Execution](thai_ocr/runner.py) caps calls across workers. Reliability counts pages with a validated, nonempty transcription divided by all input pages. A returned page may still be wrong. Time covers the reader run including retries and rendering, excluding initial splitting and final scoring.
* [Scoring](thai_ocr/scoring.py) normalizes Thai digits, whitespace and markup. Each reference line is matched once, longest first, against unused output spans. Wrong, missing and extra characters count toward CER. Text accuracy is 1 − CER. Ordered CER instead compares the whole normalized page. Number recall counts exact reference number occurrences recovered in matched spans, including repeats. It does not measure numeric precision or table structure. [Totals](thai_ocr/metrics.py) pool characters and numbers across pages. Failed reads score as empty.
* [Private replay](thai_ocr/replay.py) is optional. Holders of the original UC012.9 archive can run `make replay EVIDENCE="/absolute/path/to/use-case-012"` to check receipts under `ww-fullrun-v1`, `ww-devset-v1` and `general-v1`, rebuild optimized pages and recalculate the historical scores against [uc0129.json](reports/uc0129.json). The public demo needs none of these files. Reproducing the precise WW results requires the original authorized data.

ThaiOCRBench by the SCB 10X Typhoon team (Nonesung et al., 2025). The [pinned dataset](https://huggingface.co/datasets/typhoon-ai/ThaiOCRBench/tree/ca610d1ab33059e721251137ab1f19f936b87648) is distributed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The manifest selects 197 full-page rows and adds checksums. Images and answer keys are downloaded separately.
