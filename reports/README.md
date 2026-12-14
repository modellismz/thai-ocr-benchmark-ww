# Reading the OCR results

Download [benchmark.html](benchmark.html) and open it locally, or run `make demo` from the repository root. The demo renders [baseline.json](baseline.json). The original [UC012.9 snapshot](uc0129.json) is the reference for `make replay`.

| Measure | Calculation |
| --- | --- |
| Reliability | Divide `success` by `pages`. Subtract `first` from `success` to count recoveries. |
| Text accuracy | Subtract `cer` from 1. The scorer pools character edits across all pages, including empty reads. |
| Number recall | Divide `numbers - missed` by `numbers` when the reference contains numbers. |
| Ordered CER | Divide `ordered_edits` by `ordered_length` to include reading order in the comparison. |

Reliability uses WW documents. Accuracy uses ThaiOCRBench. Check each row's system name before comparing the two tables. The internal accuracy pipeline adds a Qwen reader to Typhoon. A null `cost_usd` means the cost was unmeasured.
