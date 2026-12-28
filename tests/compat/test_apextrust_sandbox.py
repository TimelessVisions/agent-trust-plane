"""Run sandbox against the checkout used by the repository CI matrix."""

import json
import subprocess
import sys
from pathlib import Path

SANDBOX = Path(__file__).resolve().parents[2] / "examples" / "apextrust"


def invoke(*args):
    result = subprocess.run(
        [sys.executable, *args],
        cwd=SANDBOX,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_case_boundaries():
    stats = json.loads(invoke("verify.py"))
    assert stats["sequences"] == 150
    assert stats["over_limit"] == stats["per_action_misses"] == 60
    assert stats["within_limit"] == 90
    assert stats["unnecessary_reviews"] == stats["ledger_misses"] == 0
    assert stats["race_pairs_passed"] == 10


def test_commerce_provider():
    invoke("-m", "unittest", "test_commerce", "test_gateway_demo")


def test_gateway_over_mcp():
    runs = json.loads(invoke("integration.py"))
    assert [r["lost_responses"] for r in runs] == [False, True]
    for run in runs:
        assert run["posted_cents"] == 40000
        assert run["decisions"][-1]["reason"] == "PAYMENT_EXCEEDS_BUDGET"
        assert len(run["verified_receipts"]) == 2
