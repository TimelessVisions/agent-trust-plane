"""Qualification quizzes: short guideline tests per task, like the ones labelling platforms
give before real work.

``annoqa quiz --task safety --annotator me`` asks the questions in the terminal (or takes
``--answers 2,1,3,3`` for scripts), shows an explanation and the guideline section for every
miss, and saves ``mywork/quiz-safety.json``. ``annoqa score`` adds saved quiz results to
RESULTS.md.
"""

from __future__ import annotations

import datetime as _dt
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from annoqa.practice import DATA, ROOT

PASS_MARK = 0.75
GUIDELINES = {
    "preference": "guidelines/pairwise-preference-v1.md",
    "code": "guidelines/code-evaluation-v1.md",
    "facts": "guidelines/factuality-v1.md",
    "trajectories": "guidelines/agent-trajectory-v1.md",
    "rubrics": "guidelines/rubric-authoring-v1.md",
    "process": "guidelines/process-reward-v1.md",
    "judge": "guidelines/judge-audit-v1.md",
    "safety": "guidelines/safety-redteam-v1.md",
}


@dataclass(frozen=True)
class Question:
    task: str
    id: str
    section: str
    question: str
    options: tuple[str, ...]
    answer: int
    explain: str


def load_questions(path: Path | None = None) -> list[Question]:
    path = path or DATA / "quizzes.jsonl"
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            o = json.loads(line)
            out.append(
                Question(
                    o["task"], o["id"], o["section"], o["question"], tuple(o["options"]), int(o["answer"]), o["explain"]
                )
            )
    return out


def questions_for(task: str) -> list[Question]:
    return [x for x in load_questions() if x.task == task]


def grade(task: str, answers: list[int]) -> dict[str, Any]:
    """Grade 0-based answers. Missing answers count as wrong."""
    qs = questions_for(task)
    missed = []
    for i, x in enumerate(qs):
        given = answers[i] if i < len(answers) else None
        if given != x.answer:
            missed.append(
                {
                    "id": x.id,
                    "given": None if given is None or not 0 <= given < len(x.options) else x.options[given],
                    "correct": x.options[x.answer],
                    "explain": x.explain,
                    "section": f"{GUIDELINES[task]} {x.section}",
                }
            )
    total = len(qs)
    right = total - len(missed)
    return {
        "task": task,
        "score": right,
        "total": total,
        "passed": total > 0 and right / total >= PASS_MARK,
        "missed": missed,
    }


def ask(task: str, read: Callable[[str], str] = input, write: Callable[[str], None] = print) -> list[int]:
    answers = []
    for n, x in enumerate(questions_for(task), start=1):
        write(f"\n{n}. {x.question}")
        for i, opt in enumerate(x.options, start=1):
            write(f"   {i}) {opt}")
        while True:
            raw = read("Your answer: ").strip()
            if raw.isdigit() and 1 <= int(raw) <= len(x.options):
                answers.append(int(raw) - 1)
                break
            write(f"   Type a number from 1 to {len(x.options)}.")
    return answers


def save_result(directory: Path, annotator: str, result: dict[str, Any], today: _dt.date | None = None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"quiz-{result['task']}.json"
    record = {"annotator": annotator, "date": (today or _dt.date.today()).isoformat(), **result}
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def load_results(directory: Path) -> list[dict[str, Any]]:
    out = []
    for task in GUIDELINES:
        path = directory / f"quiz-{task}.json"
        if path.exists():
            out.append(json.loads(path.read_text(encoding="utf-8")))
    return out


def results_section(directory: Path) -> list[str]:
    results = load_results(directory)
    if not results:
        return []
    lines = [
        "",
        "## Qualification quizzes",
        "",
        f"Guideline tests taken before labelling (`annoqa quiz`); pass mark {PASS_MARK:.0%}.",
        "",
        "| Task | Score | Result | Taken |",
        "|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r['task']} | {r['score']}/{r['total']} | {'pass' if r['passed'] else 'not passed'} | {r['date']} |"
        )
    return lines


def guideline_text(task: str) -> str:
    return (ROOT / GUIDELINES[task]).read_text(encoding="utf-8")
