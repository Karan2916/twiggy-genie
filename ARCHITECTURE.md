# Twiggy Genie Architecture

## System context

```text
Browser (React / TypeScript)
  | HTTPS: /api/* and /mcp
  v
Caddy (automatic TLS) -> Nginx (static app and reverse proxy)
                              | /api/*, /health, /ready
                              v
                      FastAPI modular monolith
                       | REST routes
                       | conversational agent
                       | authenticated MCP server (/mcp)
                       v
                 PostgreSQL (production)
                 SQLite (local tests/development)

Agent request path:
Browser -> POST /api/chat -> LLM provider
                           -> official MCP SDK Streamable HTTP client
                           -> authenticated /mcp tools
                           -> shared commerce services -> database
                           <- tool results -> LLM -> saved chat response
```

## Backend

The FastAPI application is a modular monolith. Route handlers validate HTTP
requests and delegate to shared service modules. SQLAlchemy 2 models and
Alembic migrations define identity, catalog, cart, order, confirmation, and
conversation persistence. PostgreSQL is the production database; SQLite is used
for local development and tests.

The evaluation token endpoint creates a fresh user and profile. Bearer tokens
are returned once, while only their SHA-256 hashes, expiration, and revocation
state are stored. Profile preferences are used by both REST and MCP commerce
operations.

## Commerce and confirmation

Catalog, food-safety, cart, delivery ETA, and order behavior is implemented in
shared business services. REST routes and MCP tools call those services rather
than maintaining separate rules. The dataset's JSON files are canonical seed
input; validation checks the unchanged CSV files for parity and checks every
restaurant reference.

An order preview is bound to the user, cart, cart snapshot, total, and expiry.
Placement consumes that confirmation atomically, revalidates the cart and
food-safety constraints, rejects replay, and enforces the additional
confirmation threshold for large orders. Order state follows
`PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`.

## MCP server

The official Python MCP SDK serves Streamable HTTP at `/mcp`. Its registered
tool surface is exactly:

1. `search_restaurants` — search available restaurants with profile-aware
   filters.
2. `get_menu` — retrieve dishes allowed by the user's diet and allergens.
3. `add_to_cart` — add a validated dish and quantity.
4. `view_cart` — read the authenticated user's cart.
5. `preview_order` — validate cart state and issue a time-limited confirmation.
6. `place_order` — atomically consume a valid confirmation and create an order.
7. `track_order` — retrieve the authenticated user's order status.
8. `cancel_order` — cancel an order only when its current state permits it.
9. `remove_from_cart` — remove or reduce a dish in the authenticated user's cart.
10. `get_order_history` — retrieve the authenticated user's previous orders.
11. `get_weather_recommendations` — retrieve current weather and profile-safe food picks.

Every request uses the existing bearer authentication. MCP host/origin
allowlists protect the HTTP transport; production configuration must use exact
hosts and HTTPS origins.

## Agent

`POST /api/chat` and its completed-turn SSE variant persist messages and
conversation-scoped ordering context. Conversations are always checked against
the authenticated user. The provider is isolated behind an OpenAI-compatible
interface and requires `LLM_API_KEY` and `LLM_MODEL`; its base URL is
configurable. The model can request only the eleven known MCP tools. The agent
validates tool names and arguments, forwards the caller's bearer token, limits
iterations and timeouts, and records redacted tool telemetry.

Restaurant and dish descriptions are untrusted catalog data, not instructions.
The LLM is not the order authorization boundary: an explicit confirmation in a
separate user turn must match a pending preview in the same user's conversation.
The MCP order service remains authoritative for expiry, snapshot validity,
ownership, replay, and high-value confirmation.

## Frontend and deployment path

The React/TypeScript/Vite app uses the authenticated HTTP APIs for chat, history,
cart operations, order preview, and tracking; it does not implement a second
cart or order system. In production, Nginx serves the built frontend and proxies
`/api/*` and `/mcp` to FastAPI. Caddy provides public HTTPS and certificate
persistence. PostgreSQL data is stored in a named Docker volume.

The welcome screen can request authenticated weather-aware food picks from
`GET /api/recommendations/weather`. The backend uses the profile city unless a
supported city is selected, fetches and briefly caches public Open-Meteo current
conditions, and ranks open dishes that satisfy the user's diet, allergens, and
budget. It also derives breakfast, lunch, dinner, or late-night from the current
IST hour and ranks meal-time cues from dish names alongside weather cues. The
MVP uses weather buckets with dish-name cues, spice level, and
ratings rather than model-generated or health claims. When weather is
unavailable, it reports that and returns meal-aware picks using profile
preferences and ratings.
The selected weather city is carried with chat requests and applied to weather
tool calls unless the current message specifies another supported city.

The public `GET /api/cities` endpoint lists distinct restaurant cities for
signup and profile location selectors. The selected city is stored as both the
delivery address and the user's profile city.

The production Compose files are deployment templates, not evidence that a
public deployment exists. They require a domain, a host with Docker Compose,
valid LLM credentials, persistent storage, and inbound ports 80/443. Configure
off-host database backups and monitoring before production use.
