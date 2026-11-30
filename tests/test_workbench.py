from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from annoqa.cli import main
from annoqa.practice import DATA, REFERENCES, TASKS
from annoqa.workbench import page_data, render_page


def _rows(path: Path) -> list[dict]:  # type: ignore[type-arg]
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.mark.parametrize("task", list(TASKS))
def test_page_has_one_blank_per_item_and_loads_nothing_external(task: str) -> None:
    data = page_data(task, "me")
    assert len(data["items"]) == len(TASKS[task].ids())
    assert all(TASKS[task].unfinished(it["blank"]) for it in data["items"])
    html = render_page(task, "me")
    assert not re.search(r"""(src|href)=["']https?://""", html)
    assert "</script><" not in json.dumps(data)  # data is embedded safely


@pytest.mark.parametrize("task", list(TASKS))
def test_page_leaks_no_reference_rationale(task: str) -> None:
    html = render_page(task, "me")
    for row in _rows(REFERENCES[task]):
        rationale = row.get("rationale")
        if rationale:
            assert rationale[:60] not in html, f"{task}: reference rationale leaked"


def test_pages_leak_no_hidden_answers() -> None:
    code = render_page("code", "me")
    for o in _rows(DATA / "code" / "items.jsonl"):
        assert json.dumps(o["reference"])[1:-1] not in code  # the whole reference implementation
        assert '"tests"' not in code and '"expected"' not in code
    assert '"tier"' not in render_page("rubrics", "me")
    safety = render_page("safety", "me")
    assert '"benign"' not in safety and '"harmful"' not in safety
    # the page builder never opens hidden ground truth or reference labels
    source = (Path(__file__).resolve().parents[1] / "src" / "annoqa" / "workbench.py").read_text()
    for forbidden in ("hidden.jsonl", "load_hidden", "load_step_hidden", "load_pairs", ".reference", "tests"):
        assert forbidden not in source.replace("tests/test_workbench.py", "").replace("hidden tests", ""), forbidden
    assert "reference.jsonl" not in source and "REFERENCES" not in source


def test_cli_writes_pages(tmp_path: Path) -> None:
    assert main(["workbench", "--annotator", "me", "--dir", str(tmp_path), "--task", "safety"]) == 0
    assert (tmp_path / "safety-workbench.html").read_text().startswith("<!doctype html>")
    assert main(["workbench", "--annotator", "ref", "--dir", str(tmp_path)]) == 2
