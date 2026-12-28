"""Run with python verify.py. All identifiers and amounts are synthetic."""

import itertools
import json
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from ledger import Ledger

TOOLS = ("refund", "credit", "replacement")


def check(actual, expected):
    if actual != expected:
        raise AssertionError((actual, expected))


def replay(db, ticket, cap, actions, review=None):
    db.start("shop", ticket, "buyer", cap)
    for key, (tool, cents) in enumerate(actions):
        db.submit(
            "shop", ticket, "buyer", str(key), tool, cents, "agent-" + str(key), 0
        )
    if review is not None:
        db.review("shop", "2", "manager", review, 15)
    return db.trace("shop", ticket)


def demo(cap, review=None):
    with tempfile.TemporaryDirectory() as tmp:
        return replay(
            Ledger(Path(tmp) / "demo.db"),
            "order",
            cap,
            [(t, 20000) for t in TOOLS],
            review,
        )


def run():
    times = []
    safe = unsafe = misses = false_reviews = baseline = 0
    with tempfile.TemporaryDirectory() as tmp:
        db = Ledger(Path(tmp) / "cases.db")
        cases = itertools.product(
            itertools.permutations(TOOLS),
            [100, 200, 300, 400, 450],
            [0, 1, -1, 100, -100],
        )
        for index, (order, first, delta) in enumerate(cases):
            # First two actions consume $first of $500. Last varies around the boundary.
            ticket = str(index)
            db.start("shop", ticket, "buyer", 50000)
            amounts = [first * 50, first * 50, 50000 - first * 100 + delta]
            for i, (tool, cents) in enumerate(zip(order, amounts, strict=True)):
                start = time.perf_counter_ns()
                result = db.submit(
                    "shop",
                    ticket,
                    "buyer",
                    ticket + "/" + str(i),
                    tool,
                    cents,
                    "bot",
                    0,
                )
                times.append((time.perf_counter_ns() - start) / 1e6)
                if i < 2:
                    check(result, "ALLOW")
            if sum(amounts) > 50000:
                unsafe += 1
                misses += result != "REVIEW"
                baseline += max(amounts) <= 50000
                check(db.trace("shop", ticket)[-1][-1], first * 100)
            else:
                safe += 1
                false_reviews += result != "ALLOW"
                check(db.trace("shop", ticket)[-1][-1], sum(amounts))
        check((misses, false_reviews), (0, 0))
        for i in range(10):
            ticket = f"race{i}"
            db.start("shop", ticket, "buyer", 50000)
            gate = Barrier(2)

            def simultaneous(n, case=ticket, sync=gate):
                sync.wait(timeout=5)
                return db.submit(
                    "shop", case, "buyer", case + str(n), TOOLS[n], 30000, "bot", 0
                )

            with ThreadPoolExecutor(2) as pool:
                check(sorted(pool.map(simultaneous, [0, 1])), ["ALLOW", "REVIEW"])
            check(db.trace("shop", ticket)[-1][-1], 30000)
        for tenant in ["one", "two"]:
            db.start(tenant, "A", "buyer", 50000)

        def send(key, amount=30000, tenant="one", customer="buyer"):
            return db.submit(tenant, "A", customer, key, "refund", amount, "bot", 0)

        def review(key, yes=True, now=1, who="manager"):
            return db.review("one", key, who, yes, now)

        check(send("x"), "ALLOW")
        check(send("x"), "DUPLICATE")
        check(send("x", 1), "CONFLICT")
        check(send("x", tenant="two"), "ALLOW")
        check(send("y", customer="other"), "SCOPE_DENIED")
        for bad in [0, -1, True, 1.1, "10"]:
            check(send("bad", bad), "INVALID")
        for key in ["a", "b", "c", "d"]:
            check(send(key), "REVIEW")
        check(review("a", who="bot"), "FORBIDDEN")
        check(review("a", now=300), "EXPIRED")
        check(review("b", False), "REJECTED")
        check(review("c"), "APPROVED")
        check(review("c"), "CLOSED")
        check(review("d"), "STALE")
        check(db.trace("one", "A")[-1][-1], 60000)
        check(db.trace("two", "A")[-1][-1], 30000)
    return {
        "sequences": safe + unsafe,
        "over_limit": unsafe,
        "within_limit": safe,
        "per_action_misses": baseline,
        "ledger_misses": misses,
        "unnecessary_reviews": false_reviews,
        "race_pairs_passed": 10,
        "local_p95_ms": round(sorted(times)[int(0.95 * len(times))], 3),
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
