from __future__ import annotations

from annoqa.cli import main
from annoqa.demo import run_demo


def test_demo_reports_every_checker_as_documented() -> None:
    text, ok = run_demo()
    assert ok, text
    assert "8/8 checkers behave as documented" in text
    assert "UNEXPECTED" not in text
    assert main(["demo"]) == 0
