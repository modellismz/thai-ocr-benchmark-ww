# Thai OCR benchmark · UC012.9

Measure how often OCR returns usable text on your PDFs, then measure how accurately it reads 197 ThaiOCRBench pages with human references. This repository runs independently. The report, scoring code and tests need no service account.

**First look** — download [benchmark.html](reports/benchmark.html) and open it locally, or run the demo below. The [aggregate counts](reports/baseline.json) contain no scans, answer keys, transcriptions or service credentials.

## Start here

Use Python 3.9+ and Make. No pip packages are required. Live OCR and PDF preparation require macOS with PDFKit, osascript, sips and curl. The report and scoring tests also work on Linux.

```sh
git clone https://github.com/tkhongsap/thai-ocr-benchmark-ww.git
cd thai-ocr-benchmark-ww
make setup test demo
```

The demo prints a local HTML path. It displays recorded results. Tests exercise both workflows with simulated service responses and, on macOS, a generated PDF. Neither command uses your keys.

### 1. Set your own credentials

```sh
# Only on first setup. Preserve an existing file.
test -e .env || (umask 077 && cp .env.example .env)
chmod 600 .env
```

Edit `.env` locally or use environment variables. Never put keys in a command, Git, a ticket or a report.

| Route | Settings | Requirements |
| --- | --- | --- |
| Token Factory | `TOKEN_FACTORY_ENDPOINT` and `TOKEN_FACTORY_API_KEY` | Get the full HTTPS chat completions URL from your team. The placeholder is rejected. Your gateway must serve `typhoon-ocr2-2b` and, for accuracy, `qwen3.8-27b-fp8` with image support. |
| Gemini, default | `GEMINI_API_KEY` | Your Google [Gemini 3.5 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite) access. The script sends images directly to Google. |
| Gemini, historical route | `OPENROUTER_API_KEY` and CLI flag `--gemini openrouter` | Google only, fallback disabled, zero data retention requested. No direct Gemini key required on this route. |

Select one system to require only its credentials. There is no automatic model or service substitution. The original Qwen release may be unavailable on newer gateways. Check access before a large run. Direct Gemini has its own provider terms and does not inherit the historical OpenRouter routing or billing settings.

### 2. Check accuracy on public pages

```sh
make download
make accuracy
# One-page live smoke test. This sends images and can incur charges.
python3 -m thai_ocr accuracy --limit 1 --workers 1 --send --cap 13
# Full comparison after checking the pilot and approving the cost
python3 -m thai_ocr accuracy --send --cap 2561
```

`download` fetches missing images and references from Hugging Face and verifies their SHA-256 hashes. Rerun to resume. The viewer must still serve the pinned revision. `make accuracy` prepares pages and previews the call count. Only `--send` enables OCR. References stay local. For the historical Gemini route, add `--gemini openrouter` to either live command. The 2,561-call ceiling is a worst case, across all three systems together. To run one, add `--system registered`, `--system optimized` or `--system flash-lite` and choose a smaller cap.

### 3. Check reliability on your own PDF files

```sh
make reliability PDF="/path/to/approved.pdf"
python3 -m thai_ocr reliability "/path/to/approved.pdf" --limit 1 --workers 1 --send --cap 14
# Preview multiple PDFs together, then repeat with --send and an approved --cap
python3 -m thai_ocr reliability /path/to/approved/*.pdf
```

Use only documents approved for the selected services. The default comparison sends page images to both Token Factory and Google. For internal-only processing use `--system typhoon`. The default is two independent Typhoon runs and one Gemini run. Use `--rounds 1` for one Typhoon run or `--system flash-lite` for Gemini alone. The default upper bound is 14 calls per page, including retries. For 679 pages that is 9,506, **not** a recommended spend.

The default queue runs up to 16 workers per system, one system at a time. Reduce `--workers` for rate-limited accounts. The cap is shared across every reader and round within a command. It limits requests, not money. Authentication errors, unexpected routes or a depleted cap stop a comparison. In-flight calls may finish. Partial receipts remain private. A repeat command starts a new run and may incur new charges.

### 4. Inspect and share results

Each completed command prints its report path under `~/.thai-ocr-benchmark/runs/`. Open `report.html` directly in a browser. To combine the two comparisons, supply their own summary paths.

```sh
make report RELIABILITY="/path/to/reliability-run/summary.json" ACCURACY="/path/to/accuracy-run/summary.json"
```

Keep the data directory private. It holds input PDFs, local transcriptions, receipts and references. Only share reviewed aggregate reports. Private files use 0600 permissions and directories use 0700. To relocate the cache, pass `--home /absolute/private/folder` before the command. Keep it outside this checkout.

## Historical results

| WW reliability | First pass | Final | Failed | Reliability | Calls | Wall time | Cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Typhoon R1 | 667 | 678/679 | 1 | 99.85% | 696 | 7m 19s | Unmeasured |
| Typhoon R2 | 666 | 679/679 | 0 | 100% | 694 | 7m 24s | Unmeasured |
| Gemini 3.5 Flash-Lite via OpenRouter | 677 | 677/679 | 2 | 99.71% | 681 | 3m 17s | $1.53 |

| ThaiOCRBench, 197 pages | Text accuracy | CER | Number recall | Miss rate | Missed / 2,900 | Ordered CER |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Typhoon + Qwen, registered | 90.12% | 9.88% | 80.48% | 19.52% | 566 | 9.55% |
| Typhoon + Qwen, optimized | **93.06%** | **6.94%** | **95.41%** | **4.59%** | **133** | **8.31%** |
| Gemini 3.5 Flash-Lite via OpenRouter | 91.95% | 8.05% | 92.76% | 7.24% | 210 | 9.19% |

The observed Typhoon reliability was 1,357 successful page attempts out of 1,358 across two rounds on the same 679 private pages. Gemini completed the workload 2.24× faster than the mean Typhoon run. Its recorded cost scales to $2.26 per 1,000 pages. Internal GPU cost and direct Gemini cost are unmeasured here.

**Interpretation.** Typhoon alone handled WW reliability. Optimized Typhoon + Qwen handled the headline internal accuracy comparison. The two-model pipeline has no 679-page reliability result here. The optimized rules used part of ThaiOCRBench for tuning. Check fresh data before drawing conclusions. A new run can differ with model availability, provider settings, rendering, rate limits and document mix.

## How it works

* [Input preparation](thai_ocr/datasets.py) verifies [the pinned full-page manifest](configs/thaibench.jsonl), renders pages locally and separates answer keys from model requests.
* [Readers](thai_ocr/live.py) use the [rotation and retry rules](thai_ocr/live_rotate.py). Typhoon can rotate dense pages, change resolution, suppress repetition and stitch overlapping halves. Gemini uses the initial orientation and at most one retry. Registered Qwen checks numbers without rewriting the Typhoon text. [Optimized assembly](thai_ocr/merge.py) starts with two reads, can request two larger reads and merges supported number lines.
* [Execution](thai_ocr/runner.py) caps calls across workers. Reliability counts pages with a validated, nonempty transcription divided by all input pages. A returned page may still be wrong. Time covers the reader run including retries and rendering, excluding initial splitting and final scoring.
* [Scoring](thai_ocr/scoring.py) normalizes Thai digits, whitespace and markup. Each reference line is matched once, longest first, against unused output spans. Wrong, missing and extra characters count toward CER. Text accuracy is 1 − CER. Ordered CER instead compares the whole normalized page. Number recall counts exact reference number occurrences recovered in matched spans, including repeats. It does not measure numeric precision or table structure. [Totals](thai_ocr/metrics.py) pool characters and numbers across pages. Failed reads score as empty.
* [Private replay](thai_ocr/replay.py) is optional. Holders of the original UC012.9 archive can run `make replay EVIDENCE="/absolute/path/to/use-case-012"` to check receipts under `ww-fullrun-v1`, `ww-devset-v1` and `general-v1`, rebuild optimized pages and recalculate all scores. The public demo needs none of these files. Reproducing the precise WW results requires the original authorized data.

ThaiOCRBench by the SCB 10X Typhoon team (Nonesung et al., 2025). The [pinned dataset](https://huggingface.co/datasets/typhoon-ai/ThaiOCRBench/tree/ca610d1ab33059e721251137ab1f19f936b87648) is distributed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The manifest selects 197 full-page rows and adds checksums. Images and answer keys are downloaded separately.
