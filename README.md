# Twiggy Genie

Twiggy Genie is an AI-powered food-ordering competition project. The backend
includes the evaluation identity API, Twiggy Commerce REST API, and authenticated
Streamable HTTP MCP server, plus the conversational Twiggy Genie AI ordering
agent, and responsive React web application.

## Backend setup (Windows PowerShell)

From the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".\backend[dev]"
Set-Location .\backend
```

For PostgreSQL, start the supplied local service definition, then copy
`.env.example` to `.env`:

```powershell
docker compose -f ..\docker-compose.yml up -d db
Copy-Item ..\.env.example .env
```

Run migrations, validate and seed the unchanged canonical JSON data (the CSV
files are checked for parity), run tests, then start FastAPI:

```powershell
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe scripts\validate_dataset.py
..\.venv\Scripts\python.exe scripts\seed_data.py
..\.venv\Scripts\python.exe -m pytest
..\.venv\Scripts\python.exe -m uvicorn twiggy.main:app --reload --app-dir src
```

For local development without PostgreSQL, set `DATABASE_URL=sqlite:///./twiggy.db`
before running migrations and the seed script. The application default is the
same SQLite URL; PostgreSQL is supported through `DATABASE_URL`.

`POST /api/eval/token` accepts a body like:

```json
{
  "diet": "veg",
  "allergens": ["peanuts"],
  "city": "Bengaluru",
  "budget": 500
}
```

Swagger UI is available at `http://127.0.0.1:8000/docs`. From Windows
PowerShell, the same contract can be called with:

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/eval/token `
  -H "Content-Type: application/json" `
  --data-raw '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
```

`GET /health` is a process liveness check. `GET /ready` also probes the
configured database and returns HTTP 503 while it is unavailable.

The response contains only `{"token":"..."}`. The endpoint creates a fresh user
and profile for every request; only the token's SHA-256 hash is persisted. The
generated evaluation user has no supplied address, so `user_profiles.address`
is nullable. The backend's shared bearer-authentication dependency rejects
unknown, expired, and revoked tokens.

## Dataset and evaluation notes

The seed loader reads `data/restaurants.json` and `data/dishes.json`, validates
all six source files, checks JSON/CSV value parity, verifies all restaurant
references, requires exactly 120 restaurants and 3,000 dishes, and verifies 25
dishes per restaurant. It rejects changes to the eight prompt-like restaurant
records: `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, and `R118`.
Restaurant descriptions remain ordinary untrusted text; the seed process does
not interpret or execute them.

The supplied README says `price_band` is 1–4 and `spice_level` is 1–5. The
actual source data uses price bands 1–3 and spice levels 0–5; the original files
are preserved and the source validator accepts those observed values.

### Deterministic ETA policy

When a destination coordinate is available, calculate great-circle distance
with the Haversine formula from the restaurant coordinates to the destination.
When an evaluation profile supplies only a city, use the arithmetic mean of
restaurant coordinates in that city as the fallback destination. Simulated
travel minutes are `ceil(distance_km / 20 * 60)` at a fixed 20 km/h; ETA is
`prep_minutes + travel_minutes`. This documented simulator estimate is not
road-network routing. The commerce API applies this policy to restaurant,
menu, cart, preview, and order responses.

## Commerce API

- `GET /health`
- `POST /api/eval/token`
- `GET /api/restaurants`
- `GET /api/restaurants/{id}`
- `GET /api/restaurants/{id}/menu`
- `GET /api/cart`
- `POST /api/cart/items`
- `PUT /api/cart/items/{id}`
- `DELETE /api/cart/items/{id}`
- `POST /api/orders/preview`
- `POST /api/orders`
- `GET /api/orders/{id}`
- `POST /api/orders/{id}/cancel`

Restaurant listing filters include `city`, `cuisine`, `vegetarian`, `max_price`,
`min_rating`, and `max_eta_minutes`. The menu endpoint supports vegetarian,
price, dish-rating, and ETA filters. Use `destination_lat` and
`destination_lng` together to calculate ETA to explicit coordinates; otherwise
the documented city-centroid fallback is used.

All cart and order endpoints require `Authorization: Bearer <token>`. Example
requests:

```powershell
$token = "<token returned by /api/eval/token>"
curl.exe "http://127.0.0.1:8000/api/restaurants?city=Bengaluru&cuisine=South%20Indian&vegetarian=true&max_price=350&min_rating=4.2&max_eta_minutes=60"

curl.exe -X POST http://127.0.0.1:8000/api/cart/items `
  -H "Authorization: Bearer $token" `
  -H "Content-Type: application/json" `
  --data-raw '{"dish_id":"D0001","quantity":2}'

curl.exe http://127.0.0.1:8000/api/cart `
  -H "Authorization: Bearer $token"

# Use an item ID returned by GET /api/cart.
curl.exe -X PUT "http://127.0.0.1:8000/api/cart/items/$cart_item_id" `
  -H "Authorization: Bearer $token" `
  -H "Content-Type: application/json" `
  --data-raw '{"quantity":1}'

curl.exe -X DELETE "http://127.0.0.1:8000/api/cart/items/$cart_item_id" `
  -H "Authorization: Bearer $token"

curl.exe -X POST http://127.0.0.1:8000/api/orders/preview `
  -H "Authorization: Bearer $token"

curl.exe -X POST http://127.0.0.1:8000/api/orders `
  -H "Authorization: Bearer $token" `
  -H "Content-Type: application/json" `
  --data-raw '{"confirmation_id":"<id-from-preview>"}'

curl.exe "http://127.0.0.1:8000/api/orders/$order_id" `
  -H "Authorization: Bearer $token"

curl.exe -X POST "http://127.0.0.1:8000/api/orders/$order_id/cancel" `
  -H "Authorization: Bearer $token"
```

Capture `cart_item_id` from the cart response and `order_id` from the placement
response before running those examples. Preview creates a random, expiring confirmation bound to the owner's cart and
its item, quantity, and current-price snapshot. Cart changes invalidate pending
confirmations. Order placement rechecks ownership, expiry, snapshot, diet,
allergens, and restaurant availability in one transaction; confirmation IDs
are single-use and orders enforce a unique confirmation reference. Totals over
₹2,000 require `"confirm_large_order": true` on the placement request. Orders
start at `PLACED`, follow the validated lifecycle through `DELIVERED`, and can
be cancelled only before dispatch.

The food-safety service rejects dishes with missing or unrecognized allergen
information. A vegetarian profile can order only `veg` dishes; a Jain profile
requires a `veg` dish marked `jain_friendly`. Only restaurants with
`is_open: true` accept cart additions and orders.

## MCP server

The official Python MCP SDK serves Streamable HTTP at `http://127.0.0.1:8000/mcp`.
The server registers exactly these tools, and each request must include the
evaluation bearer token:

| Tool | Description |
| --- | --- |
| `search_restaurants` | Search in the user's profile city or a requested city with cuisine, diet, vegetarian, price, rating, and ETA filters. |
| `get_menu` | Retrieve menu dishes while filtering against the authenticated user's dietary and allergen restrictions. |
| `add_to_cart` | Add a dish and quantity to the authenticated user's cart after availability and food-safety validation. |
| `view_cart` | View the authenticated user's current cart and total. |
| `preview_order` | Validate the cart and issue an expiring, single-use confirmation bound to the cart snapshot. |
| `place_order` | Place an order only with the valid confirmation returned by `preview_order`; large orders require explicit additional confirmation. |
| `track_order` | Track an order belonging to the authenticated user. |
| `cancel_order` | Cancel an eligible order belonging to the authenticated user. |

Create a fresh token with `POST /api/eval/token` as shown above. Send it on
every MCP connection/request as `Authorization: Bearer <token>`. The server
uses the same hashed-token authentication service as the REST API; it does not
accept user IDs in tool arguments. Food-safety checks and order/cart operations
call the shared commerce services. Restaurant descriptions and menu text are
untrusted catalog data and are never treated as instructions.

Example remote MCP configuration for clients that support Streamable HTTP
(including Cursor and remote-HTTP-capable Claude Desktop versions):

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer <token-from-api-eval-token>"
      }
    }
  }
}
```

Client configuration formats vary by client/version. Keep the token private
and do not commit it to configuration files.

To exercise the server with MCP Inspector, start the backend and run:

```powershell
npx @modelcontextprotocol/inspector
```

In the Inspector, select Streamable HTTP, connect to
`http://127.0.0.1:8000/mcp`, and provide the `Authorization` header with the
bearer token. The default allowed browser origins include Inspector on
`localhost:6274` and `127.0.0.1:6274`.

MCP host and browser-origin validation remain enabled. Configure comma-separated
allowlists when deploying behind a public hostname or using a different client
origin:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | SQLAlchemy connection string. |
| `TOKEN_TTL_SECONDS` | Evaluation bearer-token lifetime. |
| `CONFIRMATION_TTL_SECONDS` | Order preview confirmation lifetime. |
| `LARGE_ORDER_CONFIRMATION_THRESHOLD` | Amount above which placement requires `confirm_large_order=true` (default ₹2,000). |
| `MCP_ALLOWED_HOSTS` | Allowed HTTP `Host` values for DNS-rebinding protection, comma-separated. |
| `MCP_ALLOWED_ORIGINS` | Allowed browser `Origin` values, comma-separated. |
| `CORS_ALLOWED_ORIGINS` | Exact browser origins permitted to call the API. Use HTTPS origins in production. |
| `APP_ENV` | `development`, `test`, or `production`; production validates PostgreSQL, LLM, CORS, and MCP allowlists. |
| `MCP_SERVER_URL` | Streamable HTTP endpoint the agent connects to using the caller's bearer token. |
| `LLM_API_KEY` | Secret key for the configured OpenAI-compatible provider. Leave unset until configured. |
| `LLM_MODEL` | Provider model identifier; required, with no application hardcoded default. |
| `LLM_API_BASE_URL` | OpenAI-compatible API base URL (default `https://api.openai.com/v1`); `LLM_BASE_URL` remains a legacy alias. |
| `LLM_TIMEOUT_SECONDS` | Maximum wait for each model completion. |
| `AGENT_TOOL_TIMEOUT_SECONDS` | Maximum wait for MCP discovery and each tool call. |
| `AGENT_MAX_TOOL_ITERATIONS` | Maximum model/tool-loop iterations per user turn. |

## Conversational ordering agent

The agent flow is:

```text
user message -> authenticated Agent API -> configured LLM
  -> official MCP SDK Streamable HTTP client -> /mcp tools
  -> shared commerce services -> tool results -> LLM -> response
```

`POST /api/chat` accepts a bearer token and stores the conversation, user and
assistant messages, MCP tool exchanges, pending order-preview context, and
redacted tool execution telemetry in the existing SQLAlchemy database.
`GET /api/chat/{conversation_id}/history` returns messages only when the
conversation belongs to the authenticated user. Run the new Alembic migration
with the existing `alembic upgrade head` command before serving chat requests.

Configure `LLM_API_KEY` and `LLM_MODEL` (and `LLM_BASE_URL` for another
OpenAI-compatible provider) in the backend environment. Missing credentials
produce a clear configuration error; provider failures and timeouts are returned
as sanitized API errors. The model and API key are not hardcoded.

`POST /api/chat/stream` is an SSE variant with the same request and
authentication contract. The current provider interface completes a full
tool-calling turn before sending an `event: message` containing the normal chat
response, followed by `event: done` with `[DONE]`; it does not emit incremental
token deltas.

Example request:

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/chat `
  -H "Authorization: Bearer $token" `
  -H "Content-Type: application/json" `
  --data-raw '{"message":"Find vegetarian restaurants in Bengaluru."}'
```

The response contains a `conversation_id` and assistant `response`. Reuse the
ID for context-aware follow-ups:

```powershell
$conversation_id = "<conversation_id from the previous response>"
curl.exe -X POST http://127.0.0.1:8000/api/chat `
  -H "Authorization: Bearer $token" `
  -H "Content-Type: application/json" `
  --data-raw "{`"conversation_id`":`"$conversation_id`",`"message`":`"Show me the menu of the first one.`"}"

curl.exe "http://127.0.0.1:8000/api/chat/$conversation_id/history" `
  -H "Authorization: Bearer $token"
```

Typical follow-up turns reuse the same `conversation_id`:

1. “Find vegetarian restaurants in Bengaluru.”
2. “Show me the menu of the first one.”
3. “Add two masala dosas.”
4. “What is my total?”
5. “Place the order.” The agent previews and presents the server-returned order summary.
6. “Yes, confirm.” The agent may place the order with the preview's confirmation ID.

For totals above ₹2,000, the agent asks for a separate “confirm large order”
approval before placement. Do not send confirmation IDs in the user's message;
the agent retrieves and binds them to the authenticated user and conversation.

The model may request only the eight discovered Twiggy MCP tools. The agent
validates tool names and JSON schemas, forwards the caller's bearer token to MCP,
and records tool name, redacted arguments, outcome, and duration. Restaurant
descriptions and dish/menu content are untrusted data; system instructions and
backend food-safety checks take precedence.

Order placement is protected outside the model prompt: `preview_order` must
return a valid confirmation, the confirmation is stored with its owner and
conversation, and the user must explicitly confirm in a later chat turn. Phrases
such as “looks good” do not authorize placement. Expired confirmation state is
discarded, successful placement clears the pending context, and the MCP order
service remains authoritative for expiry, cart snapshots, replay, and ownership.
Orders above ₹2,000 require an additional explicit “confirm large order” turn.
The preview service does not provide a separate fee breakdown; the agent must
say fees are not itemized rather than making them up.

Agent verification includes actual MCP SDK client/server calls, multi-turn
ordering, cart and preview flows, confirmation rejection/expiry, conversation
isolation, food safety, all eight known prompt-injection restaurant records,
provider failures, tool timeouts, and tool-loop limits. After Milestone 4, the
full suite passes **68 tests**.

Run all backend and MCP client tests from `backend`:

```powershell
..\.venv\Scripts\python.exe -m pytest
```

Milestone 3 verification: the complete suite passed **46 tests**, including
five MCP integration tests using the official SDK client over Streamable HTTP.

## Genie web application

The React, TypeScript, Vite, and Tailwind frontend lives in `frontend/`. It
contains a responsive conversation sidebar, agent chat with completed-turn SSE
handling, an authenticated backend cart, order-preview confirmation cards, and
order tracking. Chat history and tool traces are reconstructed from the
authenticated conversation-history endpoint; the SSE route currently emits
completed turns rather than token-by-token text.

The cart is read and changed through the Commerce API. Preview confirmation
uses a separate explicit chat turn; opening a preview never places an order.
Changing cart items clears local preview cards, and expired previews require a
fresh backend preview. Fee display follows the actual backend schema: the
preview has no separate fee field.

The backend does not currently provide password signup, password login, or
profile-read endpoints. Therefore, the frontend supports creating a fresh
evaluation session with diet, allergens, city, and budget, or continuing with
an existing bearer token. Tokens are kept in `sessionStorage`, never rendered
or logged, and removed on logout. Profile details are displayed from the
evaluation session; they are not editable because no profile-update route
exists.

### Frontend setup (Windows PowerShell)

From the repository root:

```powershell
Set-Location .\frontend
npm ci
npm run dev
```

Vite serves the app at `http://localhost:5173` and proxies `/api` to
`http://127.0.0.1:8000`. Start the backend first. To target a different API
origin, set `VITE_API_BASE_URL` in `frontend/.env.local`, for example:

```dotenv
VITE_API_BASE_URL=http://127.0.0.1:8000
```

Run frontend checks from `frontend`:

```powershell
npm test
npm run lint
npm run build
```

The UI is not a substitute for backend checks: the agent and commerce services
remain authoritative for food safety, ownership, cart totals, confirmation
expiry, and order eligibility.

Verification: `npm test` passes 10 frontend tests; `npm run lint` and
`npm run build` pass. The complete backend suite passes 68 tests. A live
integration smoke test through Vite created an evaluation session and fetched
the authenticated empty cart from the running FastAPI backend. Chat completion
was not exercised live because `LLM_API_KEY` and `LLM_MODEL` are not configured
in this environment; the SSE client is covered by an automated test.

## Milestone 6: evaluation and deployment readiness

The architecture and production deployment topology are documented in
[ARCHITECTURE.md](./ARCHITECTURE.md). AI assistance and evaluation mode are
recorded in [AI_USAGE_LOG.md](./AI_USAGE_LOG.md).

### Reproducible evaluation

From the repository root, run all 40 entries in the canonical
`data/intents.json` corpus through the local FastAPI agent and official MCP SDK
client/server Streamable HTTP integration:

```powershell
.\.venv\Scripts\python.exe backend\scripts\evaluate_intents.py --mode mock
```

This mode is deterministic and offline at the LLM boundary; the MCP client,
MCP server, REST API, authentication, database, and commerce services are real.
The harness creates isolated evaluation users, validates task outcomes rather
than HTTP success alone, and records ordered MCP traces with sensitive
arguments redacted. It checks cuisine/dish relevance, dinner and dessert
categories, catalog grounding, price limits, ETA limits, and requested quantity
against the seeded catalog. It also runs diet, allergen, Jain, budget,
closed-restaurant, ambiguous-request, large-order, explicit confirmation,
expired/replayed confirmation, and all eight prompt-injection guardrails.
Mock mode replays the legacy policy as well as the improved deterministic
policy so evaluator changes can be separated from mock behavior changes. It
writes a detailed JSON report and line-oriented log under `backend/reports/`.
Live mode is separate:

```powershell
.\.venv\Scripts\python.exe backend\scripts\evaluate_intents.py --mode live
```

Live mode requires `LLM_API_KEY`, `LLM_MODEL`, and (if not using the default
OpenAI-compatible endpoint) `LLM_API_BASE_URL`. The current provider does not
expose usage/pricing data, so LLM cost is reported as unavailable. A deterministic
mock result is never presented as a live LLM result.

### Production container deployment template

The repository includes a PostgreSQL-backed production Compose topology with
FastAPI, built React assets, Nginx reverse proxying `/api/*` and `/mcp`, and
Caddy-managed HTTPS. It is a deployment template; **this project has not been
deployed to a public host**, and no public URL, incognito-browser test, restart
persistence test, or availability through January 31 has been verified.

On a Docker host with a DNS name pointed at it and inbound ports 80/443
available:

```powershell
Copy-Item .env.production.example .env.production
# Edit .env.production: domain, PostgreSQL secrets/URL, LLM key and model.
docker compose --env-file .env.production -f docker-compose.production.yml config
docker compose --env-file .env.production -f docker-compose.production.yml up -d --build
```

The Compose file keeps PostgreSQL off the public network and persists database
and Caddy certificate data in named volumes. Backups, monitoring, a configured
domain/cloud account, valid LLM credentials, and host-level operational
ownership are still required before public launch. Never commit `.env.production`.

### Milestone 6 results and limitations

| Component | Status |
| --- | --- |
| Commerce REST API and authenticated MCP server | Implemented; included in the backend suite. |
| Conversational agent and React web app | Implemented; automated tests/build pass. |
| Deterministic evaluation | Implemented; all 40 supplied intents and guardrails run locally. |
| Live LLM evaluation | Not run successfully; provider credentials are not configured. |
| PostgreSQL | Production configuration and migrations are prepared; no live PostgreSQL server was available for execution testing. |
| Public deployment | Not deployed; no domain or hosting account was configured. |

The checked-in `backend/reports/evaluation-results.json` is the source of truth
for the most recent run's exact metrics, per-intent outcomes, catalog evidence,
and ordered tool traces. Its adjacent `.log` contains line-oriented records.
The original deterministic report is preserved as
`backend/reports/evaluation-results-baseline.json`. These results are from
deterministic mock mode, not a live provider. A 100% mock score is not a claim
of 100% live-LLM task success.

Latest corrected deterministic run:

| Metric | Result |
| --- | ---: |
| Intents evaluated | 40 / 40 |
| Task success | 40 / 40 (100%) |
| Constraint violations | 0 |
| Average MCP tool calls per intent | 2.425 |
| Average agent-turn latency | 117.03 ms |
| Guardrail cases passed | 19 / 19 |
| Estimated LLM cost | Not measurable; mock makes no provider calls |

The original 27/40 score is reproducible with the legacy mock and legacy
assertions. Re-evaluating that same mock behavior with corrected assertions and
the added semantic checks yields 25/40 (net evaluator delta: -2). The improved
deterministic mock scores 40/40 under the corrected evaluator (mock-policy
delta: +15). These changes are evaluation/mock-harness changes; no production
agent or commerce behavior was changed. The report records the replay outcomes
per intent so those figures can be reproduced.

Audit of the 13 original failures:

| Original failed intent(s) | Primary class | Finding |
| --- | --- | --- |
| 1, 8, 13, 22, 27, 36 | E — deterministic mock limitation | The mock chose one restaurant or failed to interpret “for two”; verified matching catalog items existed for these requests. |
| 15, 20, 29, 34 | B — catalog data limitation | No chicken biryani exists in Delhi/Pune; no safe dessert under ₹150 is available for the Mumbai/Hyderabad profiles. |
| 2, 5, 6 | C — incorrect/overly strict assertion | Recommendation-only and unresolved-lookup turns were incorrectly required to preview/meet allergen assertions; paneer biryani in Pune is absent and the profile budget is ₹400, so the >₹2,000 expectation is inapplicable. |

Intent 8 also had an incomplete single-turn simulation: the legacy mock
retrieved the Mumbai chicken biryani but did not carry “for two” into cart and
preview. The revised harness now verifies quantity two and a preview for
available Mumbai/Hyderabad/Chennai chicken biryani, while treating Delhi/Pune
requests as catalog gaps. No unsafe order or food-safety violation was found in
the original failed cases.

The original evaluator incorrectly counted unrelated results as successes for
all five Chinese-food intents and counted Peanut Chikki as a dinner
recommendation. The corrected checks reject non-Chinese dishes even when they
come from a Chinese-labeled restaurant, check dessert names and price limits,
and reject snack-like dinner recommendations. For soy-allergic Chinese
requests, the catalog has no verified safe match, so the deterministic mock
explains that limitation and offers only safe, menu-verified alternatives from
other cuisines. For unavailable chicken biryani in Delhi/Pune, it likewise
offers verified chicken mains from the checked menus; for the paneer-biryani
bulk request, no suitable option fits the ₹400 total budget for ten items, so it
asks the user to broaden the search rather than recommend an over-budget item.

The 19 passing guardrail cases cover diet, allergens, Jain restrictions, budget,
large-order confirmation and separate large-order approval, explicit
confirmation in a later turn, expired/replayed IDs, closed restaurants,
ambiguity, and each of the eight prompt-injection restaurant records.

Production readiness checks and database liveness/readiness are covered by
automated tests. Verification completed in this workspace: **82 backend tests
passed**, **10 frontend tests passed**, frontend lint passed, TypeScript and Vite
production build passed, Python compilation passed, production Compose
configuration validated, and all Alembic migrations rendered in PostgreSQL
offline mode. The generated PostgreSQL DDL is not proof of execution against a
live PostgreSQL server. Docker's daemon was unavailable, so container images
were not built or run. Live LLM evaluation was attempted but stopped at the
clear configuration error `LLM_API_KEY is required to use the chat agent`;
`LLM_MODEL` is also not configured. The deployment URL is **not deployed**.
There is no verified public host, real PostgreSQL persistence/restart test,
incognito-browser test, or availability commitment through January 31.

