# Reading the OCR results

## Your four runs

Each command creates its own folder. Open the printed `report.html` path for a table, or use the adjacent `summary.json` to build your own. Copy one row per run. Use the first item in `reliability` for runs 1 and 2 and the first item in `accuracy` for runs 3 and 4.

| Measure | Calculation |
| --- | --- |
| Reliability | Divide `success` by `pages`. Subtract `first` from `success` to count recoveries. |
| Text accuracy | Subtract `cer` from 1. The scorer pools character edits across all pages, including empty reads. |
| Number recall | Divide `numbers - missed` by `numbers` when the reference contains numbers. |
| Ordered CER | Divide `ordered_edits` by `ordered_length` to include reading order in the comparison. |

Format the calculated rates as percentages. For example, 678 successful pages divided by 679 gives 99.85% reliability. The `calls` field includes retries. Runtime includes rendering and retries and excludes initial splitting and final scoring. A null `cost_usd` means the cost was unmeasured.

## Example results · 14 December 2026, evening in Bangkok

Download [benchmark.html](benchmark.html) and open it locally, or run `make demo` from the repository root. The demo renders [baseline.json](baseline.json). The original [UC012.9 snapshot](uc0129.json) is the reference for `make replay`.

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

On Token Factory, the WW run used Typhoon alone and the accuracy run added Qwen4. The optimized rules were tuned on part of ThaiOCRBench. Check fresh documents before generalizing.

## Combine two reports

Keep raw runs and failed page IDs private. Share only reviewed aggregates.

To display one reliability summary alongside one accuracy summary, run the following command. It accepts one file per measure.

```sh
make report RELIABILITY="/path/to/reliability-run/summary.json" ACCURACY="/path/to/accuracy-run/summary.json"
```

## Scoring and historical replay

* [Scoring](../thai_ocr/scoring.py) normalizes Thai digits, whitespace and markup. Each reference line is matched once, longest first, against unused output spans. Wrong, missing and extra characters count toward CER. Text accuracy is 1 − CER. Ordered CER instead compares the whole normalized page. Number recall counts exact reference number occurrences recovered in matched spans, including repeats. It does not measure numeric precision or table structure. [Totals](../thai_ocr/metrics.py) pool characters and numbers across pages. Failed reads score as empty.
* [Private replay](../thai_ocr/replay.py) is optional. Holders of the original UC012.9 archive can run `make replay EVIDENCE="/absolute/path/to/use-case-012"` to check receipts under `ww-fullrun-v1`, `ww-devset-v1` and `general-v1`, rebuild optimized pages and recalculate the historical scores against [uc0129.json](uc0129.json). The public demo needs none of these files. Reproducing the precise WW results requires the original authorized data.
