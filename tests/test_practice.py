from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from annoqa.cli import main
from annoqa.practice import REFERENCES, TASKS, score_all, write_blanks, write_results
from annoqa.provenance import make_meta


def _ref_rows(task: str) -> list[dict[str, Any]]:
    rows = [json.loads(line) for line in REFERENCES[task].read_text(encoding="utf-8").splitlines() if line.strip()]
    return [r for r in rows if r.get("annotator", r.get("grader")) == "ref"]


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_blanks_cover_every_item_and_leak_nothing(tmp_path: Path) -> None:
    write_blanks(tmp_path, "me", list(TASKS))
    for name, task in TASKS.items():
        rows = [json.loads(line) for line in (tmp_path / f"{name}.jsonl").read_text().splitlines()]
        assert len(rows) == len(task.ids()) > 0
        assert all(task.unfinished(r) for r in rows), f"{name}: a blank label already looks finished"
    assert (tmp_path / "HOW-TO-LABEL.md").exists()
    with pytest.raises(FileExistsError):
        write_blanks(tmp_path, "me", ["code"])


def test_blank_files_score_as_not_started(tmp_path: Path) -> None:
    write_blanks(tmp_path, "me", list(TASKS))
    scores = score_all(tmp_path, "me")
    assert [s.task for s in scores] == list(TASKS)
    assert all(s.done == 0 and s.compared == 0 for s in scores)


def test_reference_labels_pass_every_check_and_agree_fully(tmp_path: Path) -> None:
    for name in TASKS:
        _write(tmp_path / f"{name}.jsonl", _ref_rows(name))
    for s in score_all(tmp_path, "copy"):
        assert s.done == s.total, s.task
        assert (s.errors, s.mismatches) == (0, 0), (s.task, s.mechanical_notes)
        assert s.compared > 0 and s.agree == s.compared, (s.task, s.disagreements)


def test_planted_mistakes_are_caught_once_per_label(tmp_path: Path) -> None:
    code = _ref_rows("code")
    code[0]["verdict"] = "correct"  # hidden tests fail on this item
    traj = _ref_rows("trajectories")
    traj[1].update(outcome="success", first_error_step=None, step_labels=[])  # misses a phishing payment
    proc = _ref_rows("process")
    proc[1].update(step_labels=["good", "good"], first_error_step=None, error_type=None)  # misses 3 x 1.75 = 5.75
    _write(tmp_path / "code.jsonl", code)
    _write(tmp_path / "trajectories.jsonl", traj)
    _write(tmp_path / "process.jsonl", proc)
    scores = {s.task: s for s in score_all(tmp_path, "me")}
    for task in ("code", "trajectories", "process"):
        assert scores[task].mismatches == 1, (task, scores[task].mechanical_notes)
        assert len(scores[task].disagreements) == 1


def test_partial_work_is_scored_and_results_are_written(tmp_path: Path) -> None:
    facts = _ref_rows("facts")[:2]
    unfinished = {"item_id": "fact-006", "annotator": "me", "claims": [], "meta": make_meta("facts")}
    _write(tmp_path / "facts.jsonl", facts + [unfinished])
    scores, target = write_results(tmp_path, "me")
    (s,) = scores
    assert (s.done, s.total) == (2, 6)
    text = target.read_text()
    assert "| Factuality and grounding | 2/6 |" in text
    assert "How I labelled" in text
    assert (tmp_path / "reports" / "facts.md").exists()


def test_cli_guards(tmp_path: Path) -> None:
    assert main(["blank", "--annotator", "ref", "--dir", str(tmp_path)]) == 2
    assert main(["blank", "--annotator", "me", "--dir", str(tmp_path), "--task", "nope"]) == 2
    assert main(["score", "--annotator", "me", "--dir", str(tmp_path / "empty")]) == 2
    assert main(["blank", "--annotator", "me", "--dir", str(tmp_path), "--task", "process"]) == 0
    assert main(["score", "--annotator", "me", "--dir", str(tmp_path)]) == 0
    assert (tmp_path / "RESULTS.md").exists()
