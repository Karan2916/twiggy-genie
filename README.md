
# Twiggy Genie

**An AI-powered food ordering platform built with conversational AI and the Model Context Protocol (MCP).**

Twiggy Genie transforms food ordering into a natural-language conversation. Users can discover restaurants, explore menus, manage carts, preview and confirm orders, retrieve previous orders, and track deliveries using an AI-powered assistant. Its commerce capabilities are also exposed through an authenticated remote MCP server, allowing external AI clients to interact with the platform.

Built for the **India AI Open Competition**.

## Live Application

- **Web Application:** https://divine-possibility-production-5e0a5e68.up.railway.app
- **Backend API:** https://twiggy-genie-production-c1b11477.up.railway.app
- **API Documentation:** https://twiggy-genie-production-c1b11477.up.railway.app/docs
- **Remote MCP Endpoint:** https://twiggy-genie-production-c1b11477.up.railway.app/mcp
- **GitHub Repository:** https://github.com/Karan2916/twiggy-genie

## Features

### Core Competition Features

- **Restaurant Discovery:** Search restaurants across six cities and discover food based on cuisine, dietary preferences, allergens, price and availability.
- **Commerce API:** REST APIs for restaurants, menus, carts, order previews, order placement and order management.
- **Remote MCP Server:** Authenticated Streamable HTTP MCP server exposing the competition-required commerce tools.
- **AI Ordering Agent:** Conversational AI assistant powered by Azure AI Foundry GPT-4.1 that uses MCP tools to perform commerce operations.
- **Food Safety Guardrails:** Backend-enforced dietary, allergen, ownership, availability and order-confirmation validation.
- **Order Simulation:** Order lifecycle management and estimated delivery time calculation.
- **Evaluation Support:** Dedicated evaluation-token endpoint and automated intent evaluation.

### Additional Implemented Features

Twiggy Genie includes additional capabilities beyond the mandatory competition requirements:

- **User Registration and Login:** Dedicated signup and login flows with password hashing.
- **Personalized User Profiles:** Users can manage their name, address, city, dietary preference, allergens and default budget.
- **Editable Preferences:** Profile information can be updated through the application.
- **Profile-Aware Food Discovery:** Restaurant and menu discovery takes user dietary and allergen preferences into account.
- **Preference Change Validation:** Changes to dietary preferences trigger revalidation of cart items and pending order confirmations.
- **Conversation History:** Conversations can be persisted and retrieved.
- **Voice Ordering:** Browser-native Indian English (`en-IN`) speech recognition and English speech output, with voice requests sent to the existing agent. The agent is instructed to understand Hinglish and other code-switched requests; transcription accuracy depends on browser speech recognition and may vary.
- **Tool Execution Telemetry:** Agent tool activity is recorded for traceability and debugging.
- **Authenticated Cart Isolation:** Each user has an independent cart and order data.
- **Cart Item Removal:** Users can ask the assistant to remove a dish or reduce its quantity. Cart removal is atomic, owner-scoped and validates requested quantities.
- **Order History:** Users can retrieve previous orders with status and date filters.
- **IST Date Filtering:** Order-history date ranges use inclusive Indian Standard Time (IST) boundaries.
- **Short-ID Order Tracking:** Users can track orders using convenient short order identifiers.
- **Order Preview Invalidation:** Cart modifications invalidate outstanding order previews to prevent stale confirmations from being used.
- **Confirmation Security:** Order confirmations are short-lived, user-bound and single-use.
- **Responsive Web Interface:** Chat-based ordering experience with cart, profile and order-history management.
- **Weather- and Time-Aware Food Picks:** The welcome screen ranks open dishes for current city weather and IST meal period (breakfast, lunch, dinner, or late night) while honoring profile diet, allergens and budget. Users can choose another supported city, and that selection is also used for weather questions in chat. If weather data is unavailable, the app falls back to meal-aware picks based on preferences and ratings.
- **Automated Evaluation Framework:** Separate deterministic, mocked and opt-in live evaluation paths.

## System Architecture

Twiggy Genie follows a modular monolith architecture with shared commerce services. REST endpoints and MCP tools reuse the same business logic, ensuring authentication, pricing, dietary restrictions and order validation remain consistent across interfaces.

```mermaid
flowchart TD
    U[User] --> W[React Web Application]

    W --> AUTH[Authentication and Profile]
    W --> CHAT[Conversational Interface]
    W --> CART[Cart Management]
    W --> ORDERS[Order History and Tracking]

    AUTH --> API[FastAPI Backend]
    CHAT --> API
    CART --> API
    ORDERS --> API

    API --> AGENT[Genie AI Agent]
    API --> SERVICES[Shared Commerce Services]

    AGENT --> LLM[Azure AI Foundry GPT-4.1]
    AGENT --> CLIENT[Official MCP Client]

    CLIENT --> MCP[Streamable HTTP MCP Server]
    MCP --> SERVICES

    SERVICES --> GUARD[Food Safety and Business Guardrails]
    SERVICES --> DB[(PostgreSQL)]

    SERVICES --> SIM[Order Lifecycle and ETA Simulator]

    API --> HISTORY[Conversation History and Tool Telemetry]
    HISTORY --> DB

    SERVICES --> CARTOPS[Cart Add and Removal]
    SERVICES --> ORDEROPS[Order History and Tracking]
```

### Architecture Components

**1. Frontend Layer**

- React and TypeScript application.
- Conversational ordering interface.
- Authentication and profile management.
- Cart management, including item removal.
- Order preview and confirmation interface.
- Order history and tracking views.
- Server-Sent Events (SSE) chat communication.

**2. Backend Layer**

- FastAPI REST API.
- Authentication and user-profile management.
- Pydantic request and response validation.
- SQLAlchemy database access.
- Shared commerce service layer.
- Owner-scoped cart and order operations.
- Order-history retrieval with status and date filtering.

**3. AI Agent Layer**

- Azure AI Foundry GPT-4.1.
- Natural-language intent interpretation.
- Model tool-calling orchestration.
- Official Python MCP client.
- Authenticated MCP requests using the current user's bearer token.
- Conversation persistence and tool execution telemetry.
- Agent handling for cart removal and historical order retrieval.
- Short-ID order tracking support.

**4. MCP Layer**

- Official Python MCP SDK.
- Streamable HTTP transport.
- Per-user bearer-token authentication.
- Eight original competition-required tools.
- Three additional MCP tools.
- Shared service integration with the REST API.
- Tool registry validation.

**5. Data and Guardrail Layer**

- PostgreSQL persistence.
- User and profile isolation.
- Restaurant and menu catalogue.
- Cart and order persistence.
- Dietary and allergen validation.
- Atomic cart modifications.
- Order-history retrieval from existing order records.
- Confirmation invalidation and order lifecycle enforcement.

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS |
| Backend | Python, FastAPI, Pydantic |
| Database | PostgreSQL, SQLAlchemy 2.0 |
| Migrations | Alembic |
| AI Model | Azure AI Foundry GPT-4.1 |
| MCP | Official Python MCP SDK, Streamable HTTP |
| Communication | REST APIs, Server-Sent Events |
| Authentication | Bearer tokens, password hashing |
| Testing | Pytest, frontend tests, Playwright |
| Deployment | Railway, Docker, Nginx |

## Dataset

Twiggy Genie uses the competition-provided dataset without modifying its canonical source records.

| Dataset | Count |
|---|---:|
| Restaurants | 120 |
| Dishes | 3,000 |
| Sample user intents | 40 |
| Cities | 6 |
| Dishes per restaurant | 25 |

Supported cities:

- Bengaluru
- Mumbai
- Delhi
- Hyderabad
- Chennai
- Pune

The dataset includes restaurant details, cuisine information, availability, dish prices, dietary classifications, allergens, spice levels, ratings and preparation times.
Signup and profile location selectors use the distinct city names of restaurants in the database; the selected city is also stored as the delivery address.

Dataset validation checks record counts, restaurant references, dish counts and JSON/CSV parity.

## Authentication and User Profiles

The application supports:

| Endpoint | Description |
|---|---|
| `GET /api/cities` | List cities with restaurants (public, used by location selectors) |
| `POST /api/auth/signup` | Register a new account |
| `POST /api/auth/login` | Authenticate an existing user |
| `GET /api/profile` | Retrieve the authenticated user's profile |
| `PATCH /api/profile` | Update profile preferences |

User profiles support:

- Name and address.
- City.
- Dietary preference.
- Allergen restrictions.
- Default ordering budget.

Passwords are hashed. API bearer tokens are randomly generated, and only token hashes are persisted. Authenticated resources are scoped to the current user.

### Competition Evaluation Token

The required endpoint is:

`POST /api/eval/token`

Example request:

```json
{
  "diet": "veg",
  "allergens": ["peanut"],
  "city": "Bengaluru",
  "budget": 500
}
```

Example response:

```json
{
  "token": "<returned-bearer-token>"
}
```

Every request creates a fresh evaluation identity and profile. The returned token can be used for authenticated REST and MCP operations.

## MCP Server

The remote MCP endpoint is:

`https://twiggy-genie-production-c1b11477.up.railway.app/mcp`

Authentication uses:

`Authorization: Bearer <token>`

The MCP server exposes the eight original competition-required tools along with three additional tools.

### Original Competition Tools

| Tool | Purpose |
|---|---|
| `search_restaurants` | Discover restaurants using supported search criteria |
| `get_menu` | Retrieve restaurant menus with relevant filters |
| `add_to_cart` | Add dishes or update quantities |
| `view_cart` | Retrieve the authenticated user's cart |
| `preview_order` | Validate the cart and generate an order confirmation |
| `place_order` | Place an order using a valid confirmation |
| `track_order` | Retrieve order tracking information |
| `cancel_order` | Cancel an order when permitted |

### Additional MCP Tools

| Tool | Purpose |
|---|---|
| `remove_from_cart` | Remove a dish or reduce its quantity in the authenticated user's cart |
| `get_order_history` | Retrieve previous orders with status and date filters |
| `get_weather_recommendations` | Get current weather and food suggestions for the user's city |

The additional tools extend the original capabilities without replacing the original eight tool names.

The MCP server uses the same commerce services as the REST API instead of duplicating business logic. Its registry validates the expected eleven-tool configuration.

## AI Ordering Workflow

A typical conversational ordering flow:

1. The user describes what they want in natural language.
2. The AI agent interprets the request and identifies the appropriate MCP operation.
3. The agent searches restaurants using `search_restaurants`.
4. The agent retrieves relevant dishes using `get_menu`.
5. The user selects dishes and the agent updates the cart using `add_to_cart`.
6. The agent retrieves the current cart using `view_cart`.
7. The user can request a quantity change or item removal using `remove_from_cart`.
8. The agent previews the order using `preview_order`.
9. The user explicitly confirms the reviewed order.
10. The agent places the order using `place_order`.
11. The user can retrieve order status using `track_order`.
12. The user can retrieve previous orders using `get_order_history`.

The agent uses actual MCP tool calls for commerce operations rather than directly modifying database records.

## Cart Management

Cart operations are authenticated and scoped to the current user.

Supported operations include:

- Add dishes to the cart.
- Update dish quantities.
- Retrieve the current cart.
- Remove a dish completely.
- Reduce the quantity of a dish.
- Validate requested removal quantities.
- Recalculate cart totals.

### Safe Cart Removal

The `remove_from_cart` operation:

- Verifies ownership of the cart.
- Validates the requested dish and quantity.
- Performs the modification atomically.
- Returns the updated cart state.
- Invalidates outstanding order previews when the cart changes.

This ensures an old order confirmation cannot be used after modifying the reviewed cart.

## Order History and Tracking

Users can retrieve their previous orders instead of relying only on the latest order.

The `get_order_history` MCP tool supports:

- Retrieving previous orders.
- Filtering by order status.
- Filtering by date range.
- Inclusive IST date-boundary handling.
- Owner-scoped access to order records.

The implementation uses existing order records and does not require a separate order-history database table.

### Short-ID Tracking

Order tracking supports convenient short order identifiers in addition to full order identifiers.

The agent can help resolve an order using the authenticated user's order information and retrieve its current status.

## Food Safety and Business Guardrails

Important business rules are enforced by backend services, not solely through LLM prompts.

- Dishes conflicting with the user's allergen profile cannot be added or ordered.
- Dietary restrictions are checked against dish attributes.
- Jain filtering requires a vegetarian dish marked Jain-friendly.
- Cart and order operations are scoped to the authenticated user.
- Closed restaurants cannot accept new orders.
- Prices and cart totals are calculated by backend services.
- Order placement requires explicit preview confirmation.
- Restaurant descriptions and menu text are treated as untrusted catalogue data.
- Profile preference changes trigger revalidation of cart items and pending confirmations.
- Cart removal validates ownership and quantities.
- Cart modifications invalidate outstanding order confirmations.
- Order history is restricted to the authenticated user.

The LLM interprets natural language and selects tools. It is not the authority for ownership, food safety, prices or order confirmation.

### Secure Order Confirmation

`place_order` requires a valid, unexpired confirmation identifier generated by `preview_order`.

The confirmation is:

- Associated with the authenticated user.
- Bound to the reviewed cart state.
- Time-limited.
- Single-use.
- Revalidated before order placement.

Missing, expired, reused or mismatched confirmations cannot place an order.

## Order Lifecycle and ETA

Orders follow the lifecycle:

`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`

The backend includes an order-status simulator.

Estimated delivery time is calculated using preparation time and a distance-based travel estimate derived from restaurant and user location data, with a fallback when precise coordinates are unavailable.

Order tracking and cancellation are handled through authenticated commerce operations.

## Testing and Evaluation

### Backend Tests

From the `backend/` directory:

```powershell
..\.venv\Scripts\python.exe -m pytest
```

### Frontend Tests and Checks

From the `frontend/` directory:

```powershell
npm test
npm run lint
npm run build
```

### Competition Intent Evaluation

Run from the repository root:

```powershell
.venv\Scripts\python.exe backend\scripts\evaluate_intents.py --mode mock
```

The deterministic mock evaluation exercises the 40 supplied intent cases through the local agent and application/MCP integration while replacing the external LLM boundary with deterministic responses.

### Recorded Deterministic Evaluation

| Metric | Result |
|---|---:|
| Sample intents exercised | 40 |
| Task success | 40/40 (100%) |
| Constraint violations | 0 |
| Guardrail checks passed | 19/19 |
| Average MCP calls | 2.425 |
| Average latency | 117.03 ms |
| LLM cost | Not measured in mock mode |

These figures describe the recorded deterministic mock evaluation. They are not a guarantee of 100% success on hidden tests or live model conversations.

### Recorded Cart and Order-History Verification

The following results are a recorded verification snapshot for the cart-removal and order-history changes; they are not current test counts for every later change.

The latest cart-removal and order-history implementation was verified with:

| Verification | Result |
|---|---:|
| Backend test suite | 130 passed |
| Frontend test suite | 24 passed |
| Dataset tests | 14 passed |
| Lint | Passed |
| Production build | Passed |
| PostgreSQL 16 migration and smoke test | Passed |

Additional PostgreSQL smoke-test coverage included:

- Cart-removal behavior.
- Order-preview invalidation after cart changes.
- Order-history retrieval.
- Inclusive IST date-boundary filtering.
- Commerce and MCP integration.

The latest implementation's live GPT-4.1 requests were not exercised. Agent behavior is covered by scripted tests; live model behavior should be evaluated separately.

## Local Development

### Prerequisites

- Python 3.12
- Node.js and npm
- Docker Desktop
- Git

### 1. Clone the Repository

```powershell
git clone https://github.com/Karan2916/twiggy-genie.git
cd twiggy-genie
```

### 2. Set Up the Backend

From the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".\backend[dev]"
Copy-Item .env.example backend\.env
```

Start PostgreSQL:

```powershell
docker compose up -d db
```

The local Compose configuration publishes PostgreSQL on host port `5433` to avoid conflicts with a locally installed PostgreSQL service. The copied `.env.example` uses this port in `DATABASE_URL`.

Run migrations, validate and seed the dataset:

```powershell
cd backend
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe scripts\validate_dataset.py
..\.venv\Scripts\python.exe scripts\seed_data.py
```

Start the backend:

```powershell
..\.venv\Scripts\python.exe -m uvicorn twiggy.main:app --reload --app-dir src
```

The backend is available at:

`http://127.0.0.1:8000`

Swagger documentation:

`http://127.0.0.1:8000/docs`

### 3. Set Up the Frontend

Open another terminal from the repository root:

```powershell
cd frontend
npm ci
npm run dev
```

The frontend is available at:

`http://localhost:5173`

### 4. Environment Variables

See `.env.example` for documented variable names and safe placeholders.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Database connection |
| `APP_ENV` | Runtime environment |
| `LLM_API_BASE_URL` | OpenAI-compatible Azure endpoint |
| `LLM_MODEL` | Deployed model name |
| `LLM_API_KEY` | Model endpoint secret |
| `LLM_TIMEOUT_SECONDS` | Model request timeout |
| `MCP_SERVER_URL` | MCP endpoint used by the agent |
| `MCP_ALLOWED_HOSTS` | Allowed MCP hosts |
| `MCP_ALLOWED_ORIGINS` | Allowed MCP browser origins |
| `CORS_ALLOWED_ORIGINS` | Allowed frontend origins |

Never commit API keys, passwords, bearer tokens or production database URLs.

## Deployment

The production application is deployed on Railway using separate services:

- PostgreSQL database.
- FastAPI backend and MCP server.
- React frontend served through Nginx.

The frontend proxies API and MCP traffic to the backend service. Production configuration and secrets are stored in Railway environment variables.

## Future Enhancements

Potential extensions not currently implemented include:

- Group ordering through shareable links.
- Learned food preferences from previous orders.
- Live order-status updates pushed into the chat.
- Context-aware food recommendations using time of day and learned preferences.

## Project Documentation

- `ARCHITECTURE.md` – Detailed system architecture, data model, request flows and design decisions.
- `.env.example` – Environment variable template with safe placeholders.
- `evaluation/` – Automated evaluation framework and test artifacts.

---

**Twiggy Genie — Making food ordering conversational, personalized and accessible through MCP.**
