"""Single-order USD sandbox, with a simulated durable, idempotent provider.

The MCP server is a local test double only. It knows nothing about grants.
Only the trusted gateway harness should invoke it. Never connect real funds.
"""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

TOOLS = ("refund", "credit", "replacement")


class Commerce:
    """Track intent, provider commit, and acknowledgement in separate transactions."""

    def __init__(self, path):
        self.path = Path(path)
        with closing(self._connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS commerce_intent(
                    key TEXT NOT NULL PRIMARY KEY,
                    tool TEXT NOT NULL, cents INTEGER NOT NULL,
                    acknowledged INTEGER UNIQUE);
                CREATE TABLE IF NOT EXISTS commerce_provider(
                    receipt INTEGER PRIMARY KEY,
                    key TEXT NOT NULL UNIQUE,
                    tool TEXT NOT NULL, cents INTEGER NOT NULL);
            """)

    def _connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @staticmethod
    def _validate_key(key):
        if not isinstance(key, str) or not key.strip() or len(key) > 256:
            raise ValueError("Invalid sandbox operation key")

    def dispatch(self, key, tool, cents, *, interrupt=None):
        """Retry only with the same authorized operation key and payload."""
        self._validate_key(key)
        if tool not in TOOLS or type(cents) is not int or not 0 < cents <= 10**12:
            raise ValueError("Expected a supported tool and positive integer USD cents")
        if interrupt not in (None, "before_commit", "after_commit"):
            raise ValueError("Invalid interruption point")
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO commerce_intent(key,tool,cents) VALUES(?,?,?) "
                "ON CONFLICT(key) DO NOTHING",
                (key, tool, cents),
            )
            original = db.execute(
                "SELECT tool,cents FROM commerce_intent WHERE key=?", (key,)
            ).fetchone()
            if original != (tool, cents):
                raise ValueError("Operation key already bound to a different payload")

        result = self.reconcile(key)
        if result["status"] == "POSTED":
            return result
        if result["status"] != "PENDING":
            raise RuntimeError("Missing durable intent")
        if interrupt == "before_commit":
            raise TimeoutError("Interrupted before simulated provider commit")

        # The provider independently enforces key uniqueness if two retries race.
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO commerce_provider(key,tool,cents) VALUES(?,?,?) "
                "ON CONFLICT(key) DO NOTHING",
                (key, tool, cents),
            )
        if interrupt == "after_commit":
            raise TimeoutError("Simulated provider response lost")
        return self.reconcile(key)

    def reconcile(self, key):
        """Read provider truth and acknowledge a matching receipt. Never initiate an effect."""
        self._validate_key(key)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT tool,cents,acknowledged FROM commerce_intent WHERE key=?",
                (key,),
            ).fetchone()
            if row is None:
                return {"key": key, "status": "UNKNOWN"}
            tool, cents, acknowledged = row
            result = {"key": key, "tool": tool, "cents": cents}
            provider = db.execute(
                "SELECT tool,cents,receipt FROM commerce_provider WHERE key=?", (key,)
            ).fetchone()
            if provider is None and acknowledged is None:
                return {**result, "status": "PENDING", "receipt": None}
            if (
                provider is None
                or provider[:2] != (tool, cents)
                or acknowledged not in (None, provider[2])
            ):
                raise RuntimeError("Provider receipt mismatch, operator review required")
            if acknowledged is None:
                db.execute(
                    "UPDATE commerce_intent SET acknowledged=? WHERE key=?",
                    (provider[2], key),
                )
            return {**result, "status": "POSTED", "receipt": provider[2]}


def serve(path, lose_response_key=None):
    from mcp.server import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    from pydantic import StrictInt

    commerce = Commerce(path)
    server = MCPServer("ApexTrust sandbox")

    def submit(key, tool, cents):
        interrupt = "after_commit" if lose_response_key in ("*", key) else None
        try:
            return commerce.dispatch(key, tool, cents, interrupt=interrupt)
        except TimeoutError as exc:
            raise ToolError("Provider response lost. Reconcile this key before retrying.") from exc
        except (ValueError, RuntimeError) as exc:
            raise ToolError(str(exc)) from exc

    @server.tool()
    def refund(key: str, cents: StrictInt) -> dict[str, object]:
        """Simulate a USD refund for the fixed sandbox order."""
        return submit(key, "refund", cents)

    @server.tool()
    def credit(key: str, cents: StrictInt) -> dict[str, object]:
        """Simulate a USD store credit for the fixed sandbox order."""
        return submit(key, "credit", cents)

    @server.tool()
    def replacement(key: str, cents: StrictInt) -> dict[str, object]:
        """Record the USD value of a replacement for the fixed sandbox order."""
        return submit(key, "replacement", cents)

    @server.tool()
    def reconcile(key: str) -> dict[str, object]:
        """Look up an existing operation without creating a provider charge."""
        return commerce.reconcile(key)

    server.run(transport="stdio")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="SQLite sandbox file for one case")
    parser.add_argument(
        "--lose-response-key", help="Simulate a lost acknowledgement for this key or * for all keys"
    )
    args = parser.parse_args()
    serve(args.path, args.lose_response_key)
