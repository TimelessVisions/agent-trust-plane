from __future__ import annotations

from annoqa.cli import main
from annoqa.datacards import build_datacards, datacards_path
from annoqa.practice import TASKS


def test_committed_datacards_are_current() -> None:
    assert datacards_path().read_text(encoding="utf-8") == build_datacards()
    assert main(["datacards", "--check"]) == 0


def test_every_task_has_a_card_with_provenance() -> None:
    text = build_datacards()
    assert "not independent human gold" in text
    for task in TASKS.values():
        assert f"## {task.title}" in text
