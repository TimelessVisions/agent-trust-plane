from __future__ import annotations

import json
from pathlib import Path

import pytest

from annoqa.cli import main
from annoqa.practice import write_results
from annoqa.quiz import GUIDELINES, grade, guideline_text, load_questions, questions_for


def test_every_task_has_a_valid_quiz() -> None:
    qs = load_questions()
    assert len({q.id for q in qs}) == len(qs)
    for task in GUIDELINES:
        mine = questions_for(task)
        assert len(mine) >= 4, task
        for q in mine:
            assert 0 <= q.answer < len(q.options), q.id
            assert len(set(q.options)) == len(q.options), q.id
            assert len(q.explain.split()) >= 5, q.id


@pytest.mark.parametrize("task", list(GUIDELINES))
def test_every_question_cites_a_real_guideline_section(task: str) -> None:
    headings = {line.strip() for line in guideline_text(task).splitlines() if line.startswith("#")}
    for q in questions_for(task):
        assert q.section in headings, f"{q.id}: {q.section!r} is not a heading in {GUIDELINES[task]}"


def test_grading() -> None:
    qs = questions_for("safety")
    perfect = grade("safety", [q.answer for q in qs])
    assert (perfect["score"], perfect["passed"], perfect["missed"]) == (len(qs), True, [])
    wrong_two = [q.answer for q in qs]
    wrong_two[0] = (wrong_two[0] + 1) % len(qs[0].options)
    wrong_two[1] = (wrong_two[1] + 1) % len(qs[1].options)
    r = grade("safety", wrong_two)
    assert r["score"] == len(qs) - 2 and not r["passed"]
    assert r["missed"][0]["section"].startswith("guidelines/safety-redteam-v1.md ## 8.")
    assert grade("safety", [])["score"] == 0  # unanswered counts as wrong


def test_cli_saves_result_and_score_reports_it(tmp_path: Path) -> None:
    right = ",".join(str(q.answer + 1) for q in questions_for("process"))
    assert main(["quiz", "--task", "process", "--annotator", "me", "--dir", str(tmp_path), "--answers", right]) == 0
    saved = json.loads((tmp_path / "quiz-process.json").read_text())
    assert saved["passed"] and saved["annotator"] == "me"
    assert (
        main(["quiz", "--task", "process", "--annotator", "me", "--dir", str(tmp_path / "x"), "--answers", "1,1,1,1"])
        == 1
    )
    assert main(["quiz", "--task", "nope", "--annotator", "me", "--answers", "1"]) == 2
    assert main(["blank", "--annotator", "me", "--dir", str(tmp_path), "--task", "process"]) == 0
    _scores, target = write_results(tmp_path, "me")
    assert "| process | 4/4 | pass |" in target.read_text()
