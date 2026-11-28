# Joyory MCP: an AI shopping connector for an Indian beauty store

![Python](https://img.shields.io/badge/Python-3.11%2B-blue?logo=python)
![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP-orange)
![Tests](https://img.shields.io/badge/tests-92%20passing-success)
![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)

A read-only [Model Context Protocol](https://modelcontextprotocol.io) server that lets AI assistants
such as Claude and ChatGPT browse the live catalog of [Joyory](https://joyory.com), an Indian beauty
and wellness store. The assistant can search products, read full ingredient lists, compare shades,
check reviews, find cheaper alternatives and apply active coupon codes, all from real data with
nothing invented.

> Built in about 4 hours for a hackathon, then cleaned up afterwards. Joyory has no public API;
> the connector uses the JSON API that Joyory's own website calls, which was found by recording the
> site's network traffic (see [How it was built](#how-it-was-built)).

**Example conversation**

> *"I have oily, acne-prone skin. Find two fragrance-free sunscreens under ₹500 and show me pictures."*
>
> *"Compare their full ingredient lists."*
>
> *"Is there a Buy 1 Get 1 offer on either brand right now?"*

---

## Tools

| Tool | What it does |
|---|---|
| `search_products` | Keyword search with price, brand, category and stock filters, relevance ranking, sorting and paging. |
| `get_product_details` | Full details for 1-5 products: ingredients (INCI), how to use, skin types, SPF, fragrance-free, shades and sizes. |
| `get_catalog_overview` | Every category and brand, with the slugs that `search_products` filters expect. |
| `get_reviews` | Customer reviews and average rating for a product. |
| `get_similar_products` | Alternatives in the same category, optionally only cheaper or only in-stock ones. |
| `get_offers` | Active promotions (BOGO, % off, price-capped collections) with coupon codes and expiry. |

## Quick start

Requires Python 3.11 or newer.

```bash
git clone https://github.com/ahmadsurti/Joyory-MCP-Python-Based-Ecommerce-Catalog-Connector.git
cd Joyory-MCP-Python-Based-Ecommerce-Catalog-Connector

python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate

pip install -e ".[dev]"
python -m pytest          # 92 tests, no network needed
python server.py          # serves MCP on http://127.0.0.1:8000/mcp
```

Try it in a terminal without any AI client:

```bash
python scripts/demo.py --query "vitamin c serum"
```

Or explore the tools in a browser with the official MCP Inspector, connecting to
`http://127.0.0.1:8000/mcp`:

```bash
npx -y @modelcontextprotocol/inspector
```

### Connect it to Claude

Deploy it (see [Deployment](#deployment)), then in Claude go to **Settings → Connectors → Add custom
connector** and enter `https://<your-deployment>/mcp`. No authentication is needed: the server is
read-only and only exposes public catalog data.

## How it works

```
AI client ──MCP──▶ server.py ──▶ tools/*.py ──▶ client.py ──HTTPS──▶ beauty.joyory.com
 (Claude)        registers the   business logic:  the only module     (Joyory's own
                 6 tools         filter, rank,    that does HTTP:      backend API)
                                 shape responses  retries, errors
                                        │
                                        ├── normalize.py: messy Joyory JSON → clean Pydantic models
                                        └── cache.py: 10-minute in-memory cache
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for design decisions and how to add a tool.

## Project layout

```
api/index.py              Vercel serverless entry point (path recovery + lifespan workaround)
server.py                 `python server.py` launcher for local runs
src/joyory_mcp/
├── server.py             MCP app: tool registration, AI instructions, /health, landing page
├── client.py             JoyoryClient: every HTTP call to Joyory (endpoints, retries, errors)
├── tools/                One file per MCP tool (pure logic; takes a client, returns a dict)
├── normalize.py          Raw Joyory JSON → models; ingredient and fragrance analysis
├── models.py             Pydantic response models
├── cache.py              TTL + LRU in-memory cache
├── errors.py             Domain errors with safe, user-facing messages
├── config.py             Settings from environment variables
└── discovery/            Playwright-based API discovery (optional, dev-only)
scripts/
├── demo.py               Live terminal demo
└── discover_joyory.py    Re-run API discovery
tests/                    pytest suite, fully offline (HTTP is mocked)
artifacts/discovery/      Recorded discovery output (the endpoints this connector uses)
docs/                     Architecture guide + the original hackathon documents
```

## Configuration

Every setting is optional. Copy `.env.example` to `.env` to override.

| Variable | Default | Purpose |
|---|---|---|
| `JOYORY_STOREFRONT_URL` | `https://joyory.com` | Used to build product page links |
| `JOYORY_API_BASE_URL` | `https://beauty.joyory.com` | Joyory's backend JSON API |
| `JOYORY_TIMEOUT_SECONDS` | `20` | Upstream request timeout |
| `JOYORY_CACHE_TTL_SECONDS` | `600` | How long responses are cached |
| `JOYORY_MAX_RESULTS` | `100` | Max products fetched per search |
| `MCP_HOST` / `MCP_PORT` | `127.0.0.1` / `8000` | Local bind address (`PORT` on cloud hosts wins) |

## Deployment

**Vercel** (configured): import the repo in Vercel and deploy. `vercel.json` routes `/mcp`,
`/health` and `/` to `api/index.py`, and `requirements.txt` lists the runtime dependencies. Each request
is handled statelessly, as serverless requires.

**Any container host** (Render, Railway, Fly): use the start command `python server.py`. The
server binds to `0.0.0.0:$PORT` automatically when `PORT` is set. Use `/health` as the health check path.

## Development

```bash
python -m pytest            # run tests
ruff check . && ruff format . # lint + format
```

Tests never hit the network: tools are tested against a fake client (`tests/conftest.py`), and
`JoyoryClient` is tested against `httpx.MockTransport` (`tests/test_client.py`).

## Limitations

- **Unofficial API.** Joyory can change or block its internal API at any time; the connector would
  then return friendly errors until `client.py` is updated.
- **Keyword search only.** Joyory's search is keyword-based, so the AI is told to use words likely
  to appear in product names.
- **No cart or checkout.** Joyory's cart is client-side and needs login, so the connector returns
  product page links instead.
- **Joyory ignores some filters.** Price, brand and category filters are applied again on our side
  to make sure the results are right.

## How it was built

1. **Discovery before code.** Instead of scraping HTML, a Playwright script
   ([`scripts/discover_joyory.py`](scripts/discover_joyory.py)) browsed the store, recorded every
   JSON response, and scored which endpoints looked like product search, details, reviews and
   offers. The result is saved in [`artifacts/discovery/`](artifacts/discovery/).
2. **Normalize at the boundary.** Joyory's data is messy: prices stored as strings, HTML in
   descriptions, sizes hidden in shade names, ingredient lists that are sometimes just marketing
   copy. `normalize.py` turns all of this into strict Pydantic models. It also works out whether
   an ingredient list is complete before claiming a product is fragrance-free.
3. **Don't trust the upstream API.** The API ignores some filters and returns loose keyword
   matches, so results are filtered and relevance-ranked on our side, and every result is labelled
   `exact`, `partial` or `weak` so the AI knows how confident to be.
4. **Guide the AI.** The server tells the model how to behave: check offers before
   recommending, treat "no rating" as "new product", and never claim something is out of stock
   without checking.

The original hackathon documents (BRD, PRD, SRS, architecture, test plans and pitch deck) are kept in
[`docs/hackathon/`](docs/hackathon/INDEX.md).

## License

[Apache 2.0](LICENSE)
