"""Run from examples/apextrust with python -m unittest -v test_commerce."""

import sqlite3
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from commerce import Commerce


class CommerceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "sandbox.db"
        self.shop = Commerce(self.path)

    def effects(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute(
                "SELECT count(*),coalesce(sum(cents),0) FROM commerce_provider"
            ).fetchone()

    def test_no_effect_on_read_or_before_commit(self):
        self.assertEqual(self.shop.reconcile("A")["status"], "UNKNOWN")
        with self.assertRaises(TimeoutError):
            self.shop.dispatch("A", "refund", 20000, interrupt="before_commit")
        resumed = Commerce(self.path)
        self.assertEqual(resumed.reconcile("A")["status"], "PENDING")
        self.assertEqual(self.effects(), (0, 0))
        self.assertEqual(resumed.dispatch("A", "refund", 20000)["status"], "POSTED")
        self.assertEqual(self.effects(), (1, 20000))

    def test_lost_response_then_restart(self):
        with self.assertRaises(TimeoutError):
            self.shop.dispatch("B", "credit", 20000, interrupt="after_commit")
        self.assertEqual(self.effects(), (1, 20000))
        resumed = Commerce(self.path)
        receipt = resumed.reconcile("B")
        self.assertEqual(receipt["status"], "POSTED")
        self.assertEqual(receipt, resumed.dispatch("B", "credit", 20000))
        self.assertEqual(self.effects(), (1, 20000))

    def test_mismatch_fails_closed(self):
        self.shop.dispatch("C", "credit", 100)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE commerce_provider SET cents=1")
        with self.assertRaises(RuntimeError):
            self.shop.dispatch("C", "credit", 100)
        self.assertEqual(self.effects(), (1, 1))

    def test_bound_key(self):
        self.shop.dispatch("D", "replacement", 100)
        for tool, amount in [("replacement", 101), ("refund", 100)]:
            with self.assertRaises(ValueError):
                self.shop.dispatch("D", tool, amount)
        self.assertEqual(self.effects(), (1, 100))

    def test_input(self):
        for bad in [0, -1, True, "20", 12.5, 10**13]:
            with self.assertRaises(ValueError):
                self.shop.dispatch("E", "refund", bad)
        with self.assertRaises(ValueError):
            self.shop.dispatch(" ", "refund", 1)
        with self.assertRaises(ValueError):
            self.shop.dispatch("E", "transfer", 1)
        self.assertEqual(self.effects(), (0, 0))

    def test_concurrent_retry(self):
        gate = Barrier(8)

        def submit(_):
            gate.wait(timeout=10)
            return self.shop.dispatch("F", "credit", 20000)["receipt"]

        with ThreadPoolExecutor(8) as pool:
            receipts = list(pool.map(submit, range(8)))
        self.assertEqual(len(set(receipts)), 1)
        self.assertEqual(self.effects(), (1, 20000))


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "stdio.db"
            server = StdioServerParameters(
                command=sys.executable,
                args=[str(Path(__file__).with_name("commerce.py")), str(path)],
            )
            async with (
                stdio_client(server) as (read, write),
                ClientSession(read, write) as client,
            ):
                await client.initialize()
                tools = await client.list_tools()
                self.assertEqual(
                    {tool.name for tool in tools.tools},
                    {"refund", "credit", "replacement", "reconcile"},
                )
                for tool in ("refund", "credit", "replacement"):
                    result = await client.call_tool(tool, {"key": tool, "cents": 20000})
                    self.assertFalse(result.is_error)
                    self.assertEqual(result.structured_content["status"], "POSTED")
                    readback = await client.call_tool("reconcile", {"key": tool})
                    self.assertEqual(result.structured_content, readback.structured_content)
                bad = await client.call_tool("refund", {"key": "bad", "cents": True})
                self.assertTrue(bad.is_error)
                self.assertEqual(Commerce(path).reconcile("bad")["status"], "UNKNOWN")

    async def test_lost_response_over_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "lost.db"
            server = StdioServerParameters(
                command=sys.executable,
                args=[
                    str(Path(__file__).with_name("commerce.py")),
                    str(path),
                    "--lose-response-key",
                    "*",
                ],
            )
            async with (
                stdio_client(server) as (read, write),
                ClientSession(read, write) as client,
            ):
                await client.initialize()
                for tool in ("refund", "credit"):
                    request = {"key": tool, "cents": 20000}
                    lost = await client.call_tool(tool, request)
                    self.assertTrue(lost.is_error)
                    recovered = await client.call_tool("reconcile", {"key": tool})
                    self.assertEqual(recovered.structured_content["status"], "POSTED")
                    retry = await client.call_tool(tool, request)
                    self.assertEqual(retry.structured_content, recovered.structured_content)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(
                    db.execute("SELECT count(*),sum(cents) FROM commerce_provider").fetchone(),
                    (2, 40000),
                )
