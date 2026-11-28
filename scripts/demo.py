"""
Live terminal demo: search Joyory, then show details for the top result.

    pip install -e ".[dev]"
    python scripts/demo.py --query "vitamin c serum" --limit 3
"""

from __future__ import annotations

import argparse
import asyncio

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from joyory_mcp import tools
from joyory_mcp.client import JoyoryClient

console = Console()


def _price(value: float | None) -> str:
    return f"₹{value:,.0f}" if value else "N/A"


def _stock(value: bool | None) -> str:
    return {True: "[green]Yes[/green]", False: "[red]No[/red]"}.get(value, "[dim]?[/dim]")


def print_results(results: list[dict]) -> None:
    table = Table(header_style="bold white on dark_magenta", box=box.ROUNDED, show_lines=True)
    for name, width, justify in (
        ("#", 3, "left"),
        ("Product", 34, "left"),
        ("Brand", 18, "left"),
        ("Price", 10, "right"),
        ("Rating", 8, "center"),
        ("In stock", 9, "center"),
    ):
        table.add_column(name, width=width, justify=justify, overflow="fold")
    for i, p in enumerate(results, 1):
        rating = f"⭐ {p['rating']}" if p.get("rating") else "-"
        table.add_row(
            str(i), p["name"], p.get("brand") or "-", _price(p.get("price")), rating,
            _stock(p.get("in_stock")),
        )  # fmt: skip
    console.print(table)
    for i, p in enumerate(results, 1):
        console.print(f"  [dim]{i}.[/dim] {p.get('url') or 'No URL'}")


def print_detail(d: dict) -> None:
    table = Table(show_header=False, box=box.SIMPLE, padding=(0, 1))
    table.add_column("Field", style="bold cyan", width=15)
    table.add_column("Value", overflow="fold")

    def row(label: str, value: object) -> None:
        if value:
            table.add_row(label, str(value))

    ingredients = d.get("ingredients", [])
    variants = d.get("variants", [])
    row("Name", d.get("name"))
    row("Brand", d.get("brand"))
    row("Price", _price(d.get("price")))
    row("Rating", d.get("rating") and f"{d['rating']} ({d.get('rating_count')} reviews)")
    row("In stock", _stock(d.get("in_stock")))
    row("Category", d.get("category"))
    row("Description", (d.get("description") or "")[:120])
    row("How to use", (d.get("how_to_use") or "")[:100])
    row(
        "Ingredients",
        ", ".join(ingredients[:5])
        + (f" +{len(ingredients) - 5} more" if len(ingredients) > 5 else ""),
    )
    row(
        "Variants",
        variants and f"{len(variants)}: " + ", ".join(v.get("name", "") for v in variants[:3]),
    )
    row("URL", d.get("url"))
    console.print(table)


async def run_demo(query: str, limit: int) -> None:
    console.print(
        Panel.fit("[bold magenta]✨  JOYORY MCP DEMO  ✨[/bold magenta]", border_style="magenta")
    )
    client = JoyoryClient()
    try:
        console.rule(f"[bold cyan]SEARCH: '{query}'[/bold cyan]")
        result = await tools.search_products(client, query, limit=limit)
        if result.get("error"):
            console.print(f"[bold red]Search failed:[/bold red] {result['error']}")
            return
        if not result["results"]:
            console.print(f"[yellow]No results for '{query}'.[/yellow]")
            return
        print_results(result["results"])

        top = result["results"][0]
        console.rule(f"[bold cyan]DETAIL: {top['name']}[/bold cyan]")
        detail = (await tools.get_product_details(client, [top["id"]]))["products"][0]
        if detail.get("error"):
            console.print(f"[bold red]Detail failed:[/bold red] {detail['error']}")
        else:
            print_detail(detail)
    finally:
        await client.aclose()

    console.print(
        Panel.fit(
            "[bold green]✅  Demo complete[/bold green]\n"
            "[dim]Start server: python server.py\n"
            "Inspector:    npx -y @modelcontextprotocol/inspector  →  http://127.0.0.1:8000/mcp[/dim]",
            border_style="green",
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Joyory MCP live demo")
    parser.add_argument("--query", default="lipstick")
    parser.add_argument("--limit", type=int, default=3)
    args = parser.parse_args()
    asyncio.run(run_demo(args.query, args.limit))
