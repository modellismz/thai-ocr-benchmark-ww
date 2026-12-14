# Thai OCR benchmark

@AGENTS.md

Follow the shared [agent instructions](AGENTS.md) and the [README commands](README.md). The documented Gemini runs use OpenRouter with `OPENROUTER_API_KEY` and explicit `--gemini openrouter`. A direct Google key applies only to the separate direct route.

For a Gemini accuracy preview after dataset setup, run this command from the repository root.

```sh
python3 -m thai_ocr accuracy --system flash-lite --gemini openrouter
```

Check for 197 pages, the `OpenRouter (Google only)` route and a maximum of 394 calls. A preview reads the local cache without contacting the OCR service.

Use `make setup test demo` for offline verification. The demo reads the latest reviewed aggregates in `reports/baseline.json`. Historical replay checks `reports/uc0129.json`.
