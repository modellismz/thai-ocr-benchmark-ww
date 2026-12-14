# Working on the Thai OCR benchmark

Use the [README](README.md) for setup and the four live commands. Run from this repository root. Keep the standalone CLI independent of other checkouts.

## Safe runs

- Preview by removing `--send`. Only run live OCR when requested. Confirm the dataset, route and request cap before sending. A command starts a new run even if a previous attempt stopped.
- For WW reliability use `--system typhoon --rounds 1` or `--system flash-lite --gemini openrouter`. Use only PDFs approved for that route.
- For public ThaiOCRBench accuracy use `--system optimized-qwen4` or `--system flash-lite --gemini openrouter`. Verify all 197 pages. Never send reference answers.
- The documented Gemini route needs `OPENROUTER_API_KEY`. Omitting the route selects direct Google. Never silently switch providers or models.
- Keep credentials in environment variables or the ignored owner-only `.env`. Keep private runs outside Git in directories with mode 0700 and files with mode 0600. Never print keys, prompts or transcriptions.

## Verify a comparison

- Match the page IDs and input hashes across the two runs for each measure. Check the jobs and routes in each private `plan.json`.
- Count requests from the attempts in the page receipts. Include retries and larger image reads. Reconcile that count with `calls` in `summary.json`.
- Check that the score denominators agree across accuracy runs. Use the [results guide](reports/README.md) to recalculate the displayed percentages.

## Updating results

Use the latest completed full run for each system and measure. Check the plan, page hashes, receipts, scores and costs. Exclude pilots and interrupted runs. Count failed pages in the denominator. Keep unmeasured costs null.

Save only reviewed aggregates in `reports/baseline.json`. Omit failed page IDs and private paths. Date the source in Bangkok time. Update the README and regenerate the offline report from the repository root.

```sh
python3 - <<'PY'
import json
from pathlib import Path
from thai_ocr.report import render

reports = Path("reports")
data = json.loads((reports / "baseline.json").read_text())
(reports / "benchmark.html").write_text(render(data))
PY
make setup test demo
git diff --check
```

Keep `reports/uc0129.json` frozen for the historical replay. Report which checks ran live, which used fixtures and which were skipped.
