"""
scripts/discover_joyory.py
==========================
Launch Playwright, browse Joyory, capture network traffic, score API
candidates, and write artifacts/discovery/joyory_source.json.

This is how the hackathon team found Joyory's undocumented JSON API. The
server does not read the output; endpoints live in src/joyory_mcp/client.py.

Setup:
    pip install -e ".[discovery]" && playwright install chromium

Usage:
    python scripts/discover_joyory.py
    python scripts/discover_joyory.py --visible   # show browser window
"""

import argparse
import asyncio
import json
from pathlib import Path

from joyory_mcp import config
from joyory_mcp.discovery.discover import print_discovery_report, run_discovery


async def main(visible: bool = False):
    headless = not visible

    print("\n" + "=" * 60)
    print("  JOYORY API DISCOVERY")
    print("=" * 60)
    print(f"  Target: {config.STOREFRONT_URL}")
    print(f"  Browser: {'visible' if visible else 'headless'}")
    print("  This will take ~60 seconds...")
    print("=" * 60 + "\n")

    source_config = await run_discovery(headless=headless)

    # Candidates are already ranked by run_discovery (slim format, no bodies).
    candidates_path = Path("artifacts/discovery/api_candidates.json")
    ranked = json.loads(candidates_path.read_text()) if candidates_path.exists() else []
    print_discovery_report(source_config, ranked)

    out = Path("artifacts/discovery/joyory_source.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(source_config, indent=2, ensure_ascii=False), encoding="utf-8")

    confidence = source_config.get("confidence", {}).get("search", 0)
    status = "Discovery succeeded" if confidence >= 50 else "Low-confidence discovery"
    print(f"\n{status} (search confidence {confidence}). Saved endpoints to {out}")
    return source_config


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--visible", action="store_true", help="Show browser window")
    args = parser.parse_args()
    asyncio.run(main(visible=args.visible))
