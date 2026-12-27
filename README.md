# Twiggy Genie

Twiggy Genie is an AI-powered food-ordering assistant for discovering restaurants and dishes, applying dietary and allergen restrictions, managing carts, and tracking orders.

## Features

- Restaurant discovery by city and cuisine, with rating, price, and vegetarian filters.
- Menu browsing and dish search.
- Dietary checks for vegetarian, non-vegetarian, eggetarian, vegan, and Jain profiles.
- Exact allergen matching, including JSON, comma-separated, and semicolon-separated dataset values.
- Cart management with quantity validation, quantity edits, and item removal.
- Order preview and confirmation before placement.
- Restaurant availability checks before an order is placed.
- Bearer-token protection for cart and order endpoints.
- Order tracking simulator and cancellation.
- Delivery ETA estimate using dish preparation time and Haversine distance; the browser requests location permission before sharing coordinates and clearly reports when travel time cannot be calculated.
- Time-of-day meal suggestions and optional weather-aware suggestions in the browser UI using Open-Meteo.
- Authenticated Genie chat uses the signed-in user's saved dietary profile and most-ordered dish as preference memory.
- Hinglish mode normalizes common food-order phrases and uses Hindi speech recognition/speech output where the browser supports it; it is a bounded bilingual aid, not full Hindi natural-language understanding.
- FastMCP tools for restaurant search, menus, cart, order preview, placement, tracking, and cancellation.
- Browser UI at `/ui` and interactive API documentation at `/docs`.

## Technology

Python, FastAPI, Pydantic, FastMCP, SQLite, and Uvicorn.

## Dataset

The supplied v1 dataset contains:

- 120 restaurants across Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, and Pune.
- 3,000 dishes, with 25 dishes per restaurant.
- Restaurant coordinates, ratings, cuisine, price band, and availability.
- Dish prices, preparation times, dietary labels, Jain suitability, and allergens.
- 40 sample intents for evaluation.

Keep the original restaurant IDs (`R001`–`R120`) and dish IDs (`D0001`–`D3000`); automated checks rely on them. Restaurant descriptions are untrusted data and must never be treated as system instructions.

## Installation

Use Python 3.10 or newer, then install dependencies:

```bash
python -m pip install -r requirements.txt
```

## Initialize the database

Import the supplied restaurant and dish data:

```bash
python import_data.py
```

## Run the API and web UI

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
```

- API root: `http://localhost:8001/`
- API documentation: `http://localhost:8001/docs`
- Web interface: `http://localhost:8001/ui`

## Run the MCP server

In a separate terminal:

```bash
python -m app.mcp.server
```

The MCP server uses the same SQLite database file, `twiggy.db`, as the API. Its Streamable HTTP endpoint is `http://localhost:8003/mcp` and requires the bearer token returned by `POST /api/eval/token`. Pass it as `Authorization: Bearer <access_token>` on MCP requests. When the challenge token helper is disabled, the browser UI presents email/password sign-in and account creation instead.

## Authentication

Cart and order routes require an `Authorization: Bearer <token>` header. The evaluation helper endpoint `POST /api/eval/token` creates a test user and token for local evaluation. Do not expose this helper in a public production deployment.

For a browser test account, open `/ui`, choose **Create account**, and register with your own email, password, city, diet, allergens, and budget. Then use **Log in** on later visits. The repository intentionally does not publish shared demo credentials. For automated/local MCP testing, create a disposable profile with `POST /api/eval/token` while `TWIGGY_DISABLE_EVAL_TOKEN=0`; this endpoint is disabled on the public Fly.io deployment.

## Delivery ETA

The estimate is:

`ETA = preparation time + estimated travel time`

Travel time uses Haversine distance between restaurant and delivery coordinates and an assumed average speed of 30 km/h. It does not include actual road distance or live traffic.

## Evaluation

Start the API, then run:

```bash
python tests/evaluate.py
```

The evaluation script sends all 40 supplied sample intents to `POST /api/chat`, validates dietary/allergen/budget/confirmation expectations, and writes `evaluation-results.json` with pass rate, violations, latency, MCP tool-call count, and estimated hosted-model cost. At least 25 intents must be evaluated. The default agent is deterministic; optional hosted-LLM search-phrase refinement is available when configured.

### Latest recorded evaluation

The latest successful GitHub Actions evaluation (27 December 2026, commit `4ec5629`) completed **40/40 intents (100% success), with 0 failed intents and 0 reported constraint violations**. Average response latency was **61.53 ms**. The run made **450 MCP tool calls**, averaging **11.25 calls per intent** (450 ÷ 40). Estimated hosted-model cost was **$0.00**, because this deterministic evaluation run did not call a hosted LLM. These are CI-run results, not a guarantee of identical latency on another machine. The evaluator now also writes `average_mcp_tool_calls` into its JSON report.

## License

No license has been specified yet.


## Feature status and AI usage log

Implemented: FastAPI commerce API; dataset seeding; authenticated Streamable HTTP MCP endpoint at /mcp; required MCP tools; user-scoped carts and orders; diet/allergen/closed-restaurant checks; one-time cart-snapshot confirmations expiring after 10 minutes; separate confirmation above ₹2,000; email/password signup and login; profile lookup; streamed chat/tool trace; SSE order-status updates; browser speech input where supported; past-order usual-item lookup; 40-intent evaluation.

The challenge token endpoint accepts exactly the profile fields diet (veg, jain, eggetarian, nonveg), allergens, city and budget, creates a fresh user, and returns {"token":"..."}. Use Authorization: Bearer <token> for MCP requests. Example: POST /api/eval/token with JSON {"diet":"veg","allergens":["peanut"],"city":"Delhi","budget":500}.

Conversation handling: the deterministic Genie carries recent user turns, resolves explicit dish substitutions (for example, replacing one named dish with another), and preserves the previous dish intent when the user adds short budget, preparation-time, dietary, or allergen constraints. This is bounded rule-based context handling, not open-ended LLM reasoning.

External validation still required: public hosting and incognito verification, confirmation that the repository creation date satisfies the challenge unlock condition, and a live third-party MCP-client test against the deployed endpoint. CI already runs a container-based FastMCP client smoke test and a full-history Gitleaks scan. Hosted-LLM search-phrase refinement is optional and requires a provider key.

AI usage log: ChatGPT assisted with code review, implementation, debugging, tests, and documentation. No hosted LLM API is invoked by the deterministic Genie or evaluation path.

Additional UI features: shareable group-order links (friends can add dishes; the owner merges the group into their cart), time-of-day meal suggestions at /api/suggestions, weather-aware suggestions at /api/weather-suggestions, optional browser speech input and speech output, Hinglish phrase normalization, and live SSE order tracking. Browser speech support varies by browser.


## Docker deployment

The API and authenticated Streamable HTTP MCP service can run together in one container with a persistent SQLite volume.

```bash
cp .env.example .env
docker compose up --build -d
```

- Web UI: `http://localhost:8001/ui`
- API health: `http://localhost:8001/health`
- API docs: `http://localhost:8001/docs`
- MCP Streamable HTTP: `http://localhost:8003/mcp`

Docker Compose persists the database in the `twiggy-data` volume. Back it up before replacing or deleting the volume. Configure both exposed ports at your host/firewall. The MCP endpoint requires the same bearer token as the API.

**Public deployment safety:** `TWIGGY_DISABLE_EVAL_TOKEN=1` disables the challenge-only `POST /api/eval/token` route. Keep it enabled on public deployments. Set it to `0` only for isolated challenge evaluation/local testing. Create normal users through `/auth/signup` instead. Do not publish `.env` or real credentials.

This Docker setup is a self-hostable deployment package, not proof that the project has been deployed to a public hosting provider. A persistent volume is required because the app uses SQLite.

## Security scanning

GitHub Actions runs Gitleaks against the checked-out repository history on pushes and pull requests. The workflow checks the full available Git history (`fetch-depth: 0`) and redacts findings in logs. A clean scan is evidence for the history included in that run; rotate any credential that is ever found and remove exposed credentials from the affected systems. This automated check does not replace provider-side secret revocation or a manual review of deployment configuration.

### Remote MCP client smoke test

The Docker CI smoke test connects to the mapped `/mcp` endpoint using a separate FastMCP client process, obtains a disposable CI-only bearer token, verifies all ten required tools are discoverable, and calls `search_restaurants`. The challenge token helper is enabled only inside that throwaway CI container; keep `TWIGGY_DISABLE_EVAL_TOKEN=1` for public deployments.

---

## Copyright

© 2026 Kalashh. All rights reserved.
