# Twiggy Genie evaluation suite

Run from `evaluation/`:

```powershell
npm ci
npx playwright install chromium
npm test
npm run report
```

Environment variables:

- `TWIGGY_API_URL` (default `http://127.0.0.1:8000`)
- `TWIGGY_FRONTEND_URL` (default `http://127.0.0.1:5173`)
- `TWIGGY_MCP_URL` (default `${TWIGGY_API_URL}/mcp`)
- `TWIGGY_PYTHON` (Python environment containing backend dependencies)
- `TWIGGY_EVAL_DATABASE_URL` (disposable SQLite URL; default in-memory)
- `TWIGGY_SKIP_WEBSERVER=1` for externally managed services
- `LIVE_LLM=1`, `LLM_API_KEY`, `LLM_MODEL`, optional `LLM_API_BASE_URL` for live tests

Live tests are skipped unless explicitly enabled. Reports are written to `reports/evaluation.json` and `reports/evaluation.html`; credentials/tokens must not be added to reports or logs. The MCP probe inherits the token through an environment variable and never prints it.
