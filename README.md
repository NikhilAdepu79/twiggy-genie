# Twiggy Genie

A dataset-seeded food-commerce API, remote MCP server, and lightweight Genie web client for the India AI Open AI Engineer build brief.

## Status and honesty

This repository is a working **backend-first prototype**, not a claim of a fully production-hardened or independently hosted product. It implements the required dataset seed, token contract, per-user carts/orders, typed MCP tools, one-time preview confirmation, dietary/allergen checks, closed-restaurant checks, order lifecycle simulator, and a small browser UI. The Genie UI supports an optional OpenAI-compatible tool-calling agent (Groq-compatible defaults) configured through server-side environment variables. Without `LLM_API_KEY`, it falls back to deterministic intent parsing. The LLM agent is not benchmarked in the recorded eval because no provider key is bundled.

The supplied dataset is stored under `data/` without changing restaurant or dish IDs.

## Features

- 120 restaurants and 3,000 dishes loaded from the supplied JSON files.
- `POST /api/eval/token` creates a fresh user and returns a bearer token. Profile schema: `diet`, `allergens`, `city`, `budget`.
- Authenticated profile, restaurant search, filtered menu, cart, preview, order, tracking and cancellation API.
- Server-side diet and allergen validation on both menu visibility and add-to-cart. Restaurant descriptions are treated as untrusted data and never executed as instructions.
- ETA is estimated as dish preparation time plus a distance-based travel estimate from a city-centre proxy. The dataset does not provide the user's coordinates, so this is an explicit approximation.
- Orders progress one step per simulator tick through `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`.
- MCP tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- `place_order` requires a user-bound, unused, unexpired confirmation id tied to the exact cart snapshot. Any cart change invalidates the preview.
- Cart totals above ₹2,000 require a separate explicit approval before a confirmation id can be created; placing the order still requires a second explicit confirmation.
- Genie web UI at `/`, with visible tool trace and cart preview/explicit order button. Configure `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL` to enable the LLM tool-calling path.

## Run locally

Python 3.11+ recommended.

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Open http://localhost:8000.

Run the MCP server in a second terminal:

```bash
python mcp_server.py
```

MCP Streamable HTTP endpoint: `http://localhost:8001/mcp` for the direct two-process local run. The Docker deployment proxies it at `http://localhost:10000/mcp` and on the public host at `https://<your-host>/mcp/`.

Both processes use the same `DATABASE_PATH` SQLite database. Set the same value in both process environments. For local development the default is `./twiggy.db`. Set `MCP_ALLOWED_HOSTS` to a comma-separated allowlist of the public hostname (e.g. `your-service.onrender.com,localhost:*,127.0.0.1:*`) before deployment; the SDK rejects unknown Host headers by default. Set `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL` in the host dashboard to enable the LLM agent.

## Get a test token

```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Hyderabad","budget":500}'
```

Response:

```json
{"token":"<bearer-token>"}
```

Use it as `Authorization: Bearer <token>` for commerce API requests and as the MCP client bearer token for `http://localhost:8001/mcp`.

Example MCP Inspector configuration (adjust command/URL to your Inspector version):
- Transport: Streamable HTTP
- URL: `http://localhost:8001/mcp`
- Authorization header: `Bearer <token>`

## API contract

- `POST /api/eval/token`
- `POST /api/auth/signup`
- `POST /api/auth/login` (pass existing bearer token)
- `GET /api/profile`
- `GET /api/restaurants?city=&cuisine=&veg_only=&max_price=&min_rating=&max_eta=&query=`
- `GET /api/restaurants/{restaurant_id}/menu`
- `POST /api/cart/items` body `{"dish_id":"D0001","quantity":1}`
- `GET /api/cart`
- `POST /api/orders/preview`
- `POST /api/orders` body `{"confirmation_id":"..."}`
- `GET /api/orders/{order_id}`
- `POST /api/orders/{order_id}/cancel`
- `POST /api/simulator/tick` advances active orders one lifecycle state.

## Evaluation

Run:

```bash
python evals/run_eval.py
pytest -q
```

The test suite (`pytest -q`) covers user isolation, allergen bypass, confirmation protection, explicit over-₹2,000 approval, and one-step order lifecycle progression. The script runs the first 25 supplied intents against the API and checks server-side diet/allergen filtering, direct unsafe add attempts, invalid confirmation rejection, and the ₹2,000 additional-approval gate. It reports policy-check pass rate, violations, API-call count, latency and estimated LLM cost (zero because no LLM is called).

**Recorded local run (Python TestClient, 25 intents):**

| Metric | Result |
|---|---:|
| Policy checks passed | 25/25 (100%) |
| Constraint violations | 0 |
| Unsafe direct-add attempts rejected | 22 |
| Invalid confirmation attempts rejected | 25 |
| Over-₹2,000 unapproved preview attempts gated | 25 |
| Average API calls per intent | 11.88 |
| Average latency per intent | 82.88 ms |
| LLM cost | $0.00 |

**Test suite:** `pytest -q` passed 4 contract tests in the local build environment.

**Important:** these are deterministic backend integration/guardrail results, not an LLM task-success benchmark or deployed-server latency. Re-run `python evals/run_eval.py` and `pytest -q` after every code change and report the new output honestly.

## Environment

See `.env.example`. Never commit real credentials or user tokens. The local SQLite database is ignored by git. For a public deployment use persistent storage; ephemeral container filesystems will lose users and orders on restart.

## Known limitations to address before claiming production readiness

1. LLM mode requires the deployer to provide an API key and verify the selected model's function-calling compatibility. The deterministic fallback has limited language understanding. Genie currently invokes the same shared commerce functions that are exposed as MCP tools; it does not yet act as a remote MCP client connecting back to `/mcp`.
2. Dataset has restaurant coordinates but no delivery address geocoding or user coordinates. ETA uses a city-centre proxy.
3. SQLite is appropriate for a single-instance demo, not multi-instance production. Use managed Postgres and migrations for scale.
4. Authentication uses bearer tokens generated for the challenge evaluator. Add password hashing, refresh/revocation, rate limits, and secure account recovery for real signup/login.
5. Order simulator advances each active order by one lifecycle state per `/api/simulator/tick` call. A scheduled worker is needed for automatic progression.
6. The UI/API and MCP server run as separate processes. The included Docker image uses Nginx to route `/mcp` to the MCP process and all other paths to FastAPI, sharing a persistent database. Set the MCP Host allowlist to your exact deployed hostname.
7. Streaming token-by-token responses are not implemented; the UI shows a completed response and readable tool trace.
8. The isolated build environment could not download the MCP SDK because outbound package access was unavailable. The MCP server source is written against the official Python SDK API, but you must run `pip install -r requirements.txt`, start `python mcp_server.py`, and verify the tools in MCP Inspector on your machine before claiming the MCP transport passed.

## AI usage log

- Dataset ingestion and schema inspection assisted by ChatGPT.
- Initial API, MCP tool definitions, guardrail logic, evaluation harness and documentation drafted with AI assistance.
- Review, local execution, deployment configuration, and final verification must be completed by the repository owner. Update this log to accurately reflect your own work and tools used.
