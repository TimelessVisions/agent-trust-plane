"""Run the actual ATP decision path against a subprocess MCP test double."""

import asyncio
import json
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from gateway_demo import run_demo
from mcp import Client, StdioServerParameters


def validate(reply, key, tool, cents):
    data = reply.structured_content
    if (
        reply.is_error
        or not isinstance(data, dict)
        or data.get("key") != key
        or data.get("tool") != tool
        or type(data.get("cents")) is not int
        or data["cents"] != cents
        or data.get("status") != "POSTED"
        or type(data.get("receipt")) is not int
        or data["receipt"] < 1
    ):
        raise RuntimeError("Provider state unresolved. Hold for review.")
    return data


async def attempt(client, key, tool, cents, records):
    uncertain = False
    try:
        reply = await client.call_tool(tool, {"key": key, "cents": cents})
        uncertain = reply.is_error
    except TimeoutError:
        uncertain = True
    if uncertain:
        # A missing reply is never permission to issue another write.
        reply = await client.call_tool("reconcile", {"key": key})
    data = validate(reply, key, tool, cents)
    records.append({**data, "recovered": uncertain})
    return data


async def run(db, lose):
    args = [str(Path(__file__).with_name("commerce.py")), str(db)]
    if lose:
        args.extend(["--lose-response-key", "*"])
    server = StdioServerParameters(command=sys.executable, args=args)
    records = []
    loop = asyncio.get_running_loop()
    async with Client(server, read_timeout_seconds=10) as client:

        def dispatch(key, tool, cents):
            pending = asyncio.run_coroutine_threadsafe(
                attempt(client, key, tool, cents, records), loop
            )
            return pending.result(timeout=25)

        decisions = await asyncio.to_thread(run_demo, dispatch)

    with closing(sqlite3.connect(db)) as conn:
        posted = conn.execute(
            "SELECT tool,cents FROM commerce_provider ORDER BY receipt"
        ).fetchall()
        intentions = conn.execute("SELECT count(*) FROM commerce_intent").fetchone()[0]
    if posted != [("refund", 20000), ("credit", 20000)] or intentions != 2:
        raise RuntimeError(f"Unexpected provider effects: {posted}")
    if len(records) != 2 or any(r["recovered"] != lose for r in records):
        raise RuntimeError("Response-loss scenario did not run as configured")
    if [row["outcome"] for row in decisions] != ["ALLOW", "ALLOW", "DENY"]:
        raise RuntimeError("Unexpected authorization outcome")
    return {
        "lost_responses": lose,
        "decisions": decisions,
        "verified_receipts": records,
        "posted_cents": sum(c for _, c in posted),
    }


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        results = [await run(Path(tmp) / f"run-{i}.db", i) for i in (False, True)]
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
