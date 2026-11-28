# Architecture

A short guide for anyone changing this code. Read the [README](../README.md) first.

## Request flow

```
MCP request "search_products(query='sunscreen', max_price=500)"
  │
  ▼
server.py      @mcp.tool wrapper: declares the tool's schema and description for the AI,
  │            then calls tools.search_products(get_client(), ...)
  ▼
tools/search.py  1. check the cache (key = query + filters + sort)
  │              2. client.search(...)              → list of ProductSummary
  │              3. apply filters on our side (Joyory ignores some)
  │              4. score relevance, sort, cache the ranked list
  │              5. cut out the requested page, add hints for the AI, return a dict
  ▼
client.py      GET /api/user/products/all?search=sunscreen&maxPrice=500&limit=30
  │            follows the pagination cursor; retries timeouts, network errors and 5xx
  ▼
normalize.py   raw JSON product → ProductSummary (price, size, tags, rating, URL, ...)
```

## Layers and their rules

| Layer | Knows about | Must not |
|---|---|---|
| `server.py` | MCP, tool descriptions, HTTP routes | contain business logic |
| `tools/` | what each tool returns to the AI | make HTTP calls directly |
| `client.py` | Joyory endpoints, HTTP, retries | decide how results are filtered or presented |
| `normalize.py` | Joyory's raw JSON field names | do I/O |
| `models.py` | the response shapes | depend on anything else |

Only `client.py` and `normalize.py` know Joyory's internal schema. If Joyory changes its API,
those are the two files to update.

## Key decisions

- **One client, one connection pool.** `get_client()` returns a shared `JoyoryClient`. httpx clients
  are tied to an event loop, and serverless runtimes can switch loops between invocations, so the
  client is recreated whenever the loop changes.
- **Tools take the client as a parameter.** This makes them easy to test with a fake
  (`tests/conftest.py::fake_client`), with no patching.
- **Errors never leak.** `client.py` raises typed errors (`errors.py`). Tools catch them and return
  `friendly_message(exc)`, which never includes internal details. Failures are explicit:
  `get_offers` says "fetch failure, not 'no offers'" so the AI never mistakes an outage for an
  empty result.
- **IDs are validated** (`[A-Za-z0-9_-]{1,64}`) before they go into URL paths, so input like
  `../brands` can't reach other endpoints.
- **Search caches the ranked list, not the page.** Moving to the next page reuses the same fetch.
- **Cache is in-memory, TTL + LRU** (10 min, 1,000 entries). On serverless, each warm instance
  keeps its own cache, which is fine for read-only catalog data.
- **No API key, no auth.** Only public catalog data is exposed, and every tool is read-only.

## Vercel specifics (`api/index.py`)

Vercel rewrites every URL to `/api/index.py`, which loses the original path, and it never sends
ASGI lifespan events. `VercelASGI` recovers the path from a `?route=` marker added by `vercel.json`,
and starts the MCP session manager itself on the first `/mcp` request. It reaches into two private
attributes of the `mcp` library (`_session_manager`, `_has_started`), so re-run
`tests/test_vercel_endpoints.py` after upgrading `mcp`.

## Adding a tool

1. Add an endpoint method to `JoyoryClient` in `client.py` (return raw JSON or a model).
2. Create `tools/<name>.py` with `async def <name>(client, ...) -> dict`. Cache the result if it is
   expensive, and catch errors with `friendly_message`.
3. Export it from `tools/__init__.py`.
4. Register it in `server.py` with `@mcp.tool(description=...)`. The description is what the AI
   reads, so say when to call the tool and what the fields mean.
5. Add tests in `tests/test_tools.py` using the `fake_client` fixture.
