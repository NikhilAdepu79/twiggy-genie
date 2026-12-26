# Architecture

```mermaid
flowchart TD
  U[User / external MCP client] --> G[Genie web UI]
  U --> C[Claude / Cursor / MCP Inspector]
  G --> API[FastAPI Commerce API :8000]
  C --> MCP[MCP Streamable HTTP :8001]
  MCP --> S[Shared safety and commerce functions]
  API --> S
  S --> DB[(SQLite database)]
  DB --> SEED[120 restaurants + 3000 dishes]
  SIM[Order lifecycle simulator] --> DB
```

## Data model

- `users`: opaque user id, unique bearer token, diet, allergens, city, budget, address.
- `restaurants`: original dataset id and complete JSON record.
- `dishes`: original dataset id, restaurant id and complete JSON record.
- `carts`: one row per user with item ids and quantities.
- `confirmations`: one-time confirmation id, user id, cart hash, expiry, used flag.
- `orders`: user id, immutable order item snapshot, total, lifecycle status and creation time.

## Trust boundaries and safety

Restaurant descriptions and menu text are untrusted catalogue data. They are not inserted into system instructions or interpreted as commands. Search and menu results are filtered against the authenticated user's profile. `add_to_cart` independently rechecks the dish's allergens and diet and checks restaurant availability, so a caller cannot bypass safety by skipping the menu tool.

A preview creates a random confirmation id bound to the authenticated user, a hash of the exact cart snapshot, and a ten-minute expiry. `place_order` verifies all four conditions (user, id, unused, not expired) and recomputes the cart hash. It also enforces the ₹2,000 hard stop. This belongs in server code because an LLM prompt is not an authorization boundary and can be bypassed or manipulated.

## ETA trade-off

The supplied dataset has restaurant latitude/longitude but no user delivery coordinates. The prototype estimates travel time from a fixed city-centre coordinate using haversine distance and a nominal 22 km/h speed, then adds dish prep time. Replace this with geocoded delivery addresses and a routing provider for production.

## Process and deployment trade-off

The API and MCP server are separate processes that share one SQLite file. This keeps the implementation small and easy to inspect. For a public multi-instance deployment, replace SQLite with Postgres and use a reverse proxy so `/mcp` routes to the MCP process. The challenge evaluator must be able to reach the MCP Streamable HTTP endpoint with a bearer token.
