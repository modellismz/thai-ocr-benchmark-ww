# Thai OCR benchmark

@AGENTS.md

Follow the shared [agent instructions](AGENTS.md) and the [README commands](README.md). The documented Gemini runs use OpenRouter with `OPENROUTER_API_KEY` and explicit `--gemini openrouter`. A direct Google key applies only to the separate direct route.

Use `make setup test demo` for offline verification. The demo reads the latest reviewed aggregates in `reports/baseline.json`. Historical replay checks `reports/uc0129.json`.
