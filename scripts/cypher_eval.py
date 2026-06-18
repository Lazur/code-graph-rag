#!/usr/bin/env python3
# ruff: noqa: T201
"""Debug harness for the NL->Cypher pipeline against Memgraph.

Two loops:

  * NL mode (default): runs each natural-language question through the exact
    same `CypherGenerator` the agent uses, prints the generated Cypher, then
    executes it and reports row count / sample / timing. Use this to validate
    prompt changes deterministically and offline, without paying the agent's
    round-trip + token cost.

  * Raw mode (`--cypher`): skips the LLM and executes the positional args as
    Cypher directly. This is the <100ms feedback loop for iterating on query
    *shape* (e.g. checking whether `count{}` is even valid on Memgraph).

Examples:
    uv run python scripts/cypher_eval.py "how many classes are there?"
    uv run python scripts/cypher_eval.py -f scripts/eval_queries.txt
    uv run python scripts/cypher_eval.py -c "MATCH (c:Class) RETURN count(*) AS n"
    uv run python scripts/cypher_eval.py --no-exec "methods of CommercetoolsApiService"
"""

import asyncio
import sys
import time
from pathlib import Path
from typing import Annotated

import typer

# Allow running as a loose script (python scripts/cypher_eval.py ...).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from codebase_rag.config import settings  # noqa: E402
from codebase_rag.main import connect_memgraph  # noqa: E402
from codebase_rag.services.llm import CypherGenerator  # noqa: E402

app = typer.Typer(add_completion=False)


def _read_queries_file(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [s.strip() for s in lines if s.strip() and not s.strip().startswith("#")]


def _print_rows(rows: list[dict], limit: int) -> None:
    if not rows:
        print("    (0 rows)")
        return
    print(f"    {len(rows)} row(s); showing up to {limit}:")
    for row in rows[:limit]:
        print(f"      {row}")
    if len(rows) > limit:
        print(f"      ... (+{len(rows) - limit} more)")


def _execute(ingestor, cypher: str, limit: int) -> bool:
    t0 = time.perf_counter()
    try:
        rows = ingestor.fetch_all(cypher)
    except Exception as e:  # noqa: BLE001 - surface the DB error verbatim
        dt = (time.perf_counter() - t0) * 1000
        print(f"    DB ERROR ({dt:.0f} ms): {e}")
        return False
    dt = (time.perf_counter() - t0) * 1000
    print(f"    executed in {dt:.0f} ms")
    _print_rows(rows, limit)
    return True


async def _run_nl(queries: list[str], execute: bool, limit: int) -> int:
    cfg = settings.active_cypher_config
    print(f"Cypher model: {cfg.model_id} ({cfg.provider})\n")
    generator = CypherGenerator()

    ingestor_cm = connect_memgraph(batch_size=1) if execute else None
    ingestor = ingestor_cm.__enter__() if ingestor_cm else None
    failures = 0
    try:
        for i, nl in enumerate(queries, 1):
            print(f"[{i}/{len(queries)}] NL: {nl}")
            t0 = time.perf_counter()
            try:
                cypher = await generator.generate(nl)
            except Exception as e:  # noqa: BLE001
                dt = (time.perf_counter() - t0) * 1000
                print(f"    GEN FAILED ({dt:.0f} ms): {e}\n")
                failures += 1
                continue
            dt = (time.perf_counter() - t0) * 1000
            print(f"    generated in {dt:.0f} ms")
            print(f"    Cypher: {cypher}")
            if ingestor is not None and not _execute(ingestor, cypher, limit):
                failures += 1
            print()
    finally:
        if ingestor_cm:
            ingestor_cm.__exit__(None, None, None)
    return failures


def _run_raw(queries: list[str], limit: int) -> int:
    failures = 0
    with connect_memgraph(batch_size=1) as ingestor:
        for i, cypher in enumerate(queries, 1):
            print(f"[{i}/{len(queries)}] Cypher: {cypher}")
            if not _execute(ingestor, cypher, limit):
                failures += 1
            print()
    return failures


@app.command()
def main(
    queries: Annotated[
        list[str] | None,
        typer.Argument(help="NL questions, or raw Cypher with --cypher"),
    ] = None,
    file: Annotated[
        Path | None,
        typer.Option("--file", "-f", help="Read queries from file (one per line)"),
    ] = None,
    cypher: Annotated[
        bool,
        typer.Option("--cypher", "-c", help="Treat args as raw Cypher (skip the LLM)"),
    ] = False,
    no_exec: Annotated[
        bool,
        typer.Option("--no-exec", help="Generate Cypher only; do not run it"),
    ] = False,
    limit: Annotated[
        int, typer.Option("--limit", "-n", help="Max rows to print per query")
    ] = 10,
) -> None:
    """Run NL->Cypher (or raw Cypher) against Memgraph and report results."""
    items = list(queries or [])
    if file:
        items.extend(_read_queries_file(file))
    if not items:
        print("No queries given. Pass arguments or --file.")
        raise typer.Exit(2)

    if cypher:
        failures = _run_raw(items, limit)
    else:
        failures = asyncio.run(_run_nl(items, execute=not no_exec, limit=limit))

    total = len(items)
    print(f"Done: {total - failures}/{total} succeeded, {failures} failed.")
    if failures:
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
