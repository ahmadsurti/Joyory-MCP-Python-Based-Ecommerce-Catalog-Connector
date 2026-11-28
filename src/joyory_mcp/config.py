"""Runtime settings, read once from environment variables (or a local .env file)."""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

# Public storefront: used to build product page links shown to users.
STOREFRONT_URL: str = os.getenv("JOYORY_STOREFRONT_URL", "https://joyory.com").rstrip("/")

# Backend JSON API that the storefront itself calls (found via scripts/discover_joyory.py).
API_BASE_URL: str = os.getenv("JOYORY_API_BASE_URL", "https://beauty.joyory.com").rstrip("/")

TIMEOUT_SECONDS: float = float(os.getenv("JOYORY_TIMEOUT_SECONDS", "20"))
CACHE_TTL_SECONDS: int = int(os.getenv("JOYORY_CACHE_TTL_SECONDS", "600"))

# Upper bound on products fetched from Joyory for a single search (bounds memory and latency).
MAX_RESULTS: int = int(os.getenv("JOYORY_MAX_RESULTS", "100"))

# Cloud hosts (Render, Railway, ...) inject PORT and need us to listen on all interfaces.
_IN_CLOUD = bool(os.getenv("PORT") or os.getenv("RENDER"))
MCP_HOST: str = os.getenv("MCP_HOST", "0.0.0.0" if _IN_CLOUD else "127.0.0.1")
MCP_PORT: int = int(os.getenv("PORT") or os.getenv("MCP_PORT", "8000"))
