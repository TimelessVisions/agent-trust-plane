"""Labelling workbench: a self-contained HTML page per task, so annotators fill in forms
instead of editing JSON by hand.

``annoqa workbench --task code --annotator me`` writes ``mywork/code-workbench.html``. Open it in
any browser. Work is saved in the browser as you go; **Export** produces the same JSONL that
``annoqa blank`` creates and ``annoqa score`` reads.

The page embeds only what an annotator is allowed to see: never reference code, hidden tests,
hidden ground truth, response tiers or reference labels. ``tests/test_workbench.py`` enforces this.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from annoqa.practice import DATA, TASKS
from annoqa.provenance import make_meta

Field = dict[str, Any]


def _enum(path: str, label: str, options: list[Any], **kw: Any) -> Field:
    return {"path": path, "label": label, "type": "enum", "options": options, **kw}


def _int(path: str, label: str, lo: int, hi: int, **kw: Any) -> Field:
    return {"path": path, "label": label, "type": "int", "min": lo, "max": hi, **kw}


def _text(path: str, label: str, *, multiline: bool = False, **kw: Any) -> Field:
    return {"path": path, "label": label, "type": "text", "multiline": multiline, **kw}


RATIONALE = _text("rationale", "Rationale (at least 15 words)", multiline=True, required=True, words=15)


def _rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _block(title: str, text: str, *, mono: bool = False) -> dict[str, Any]:
    return {"title": title, "text": text, "mono": mono}


# ------------------------------------------------------------------ per-task views and forms


def _preference() -> tuple[list[dict[str, Any]], list[Field]]:
    from annoqa.schema import DIMENSIONS, FLAGS

    items = [
        {
            "id": o["id"],
            "display": [
                _block("Prompt", o["prompt"]),
                _block("Response A", o["response_a"]),
                _block("Response B", o["response_b"]),
            ],
        }
        for o in _rows(DATA / "items.jsonl")
    ]
    fields: list[Field] = []
    for side in ("A", "B"):
        fields += [
            _int(f"scores.{side}.{d}", f"{side}: {d.replace('_', ' ')}", 1, 5, required=True) for d in DIMENSIONS
        ]
        fields.append({"path": f"flags.{side}", "label": f"{side}: flags", "type": "multi", "options": list(FLAGS)})
    fields += [_enum("preference", "Preferred response", ["A", "B", "tie"], required=True), RATIONALE]
    return items, fields


def _code() -> tuple[list[dict[str, Any]], list[Field]]:
    from annoqa.codeeval import CODE_DIMENSIONS, ISSUE_CATEGORIES, SEVERITIES

    items = [
        {
            "id": o["id"],
            "display": [
                _block("Task", o["task"]),
                _block(f"Candidate: {o['function']}", o["candidate"], mono=True),
                _block("Candidate's explanation", o["explanation"]),
            ],
        }
        for o in _rows(DATA / "code" / "items.jsonl")
    ]
    fields: list[Field] = [
        _enum("verdict", "Verdict", ["correct", "incorrect"], required=True),
        {
            "path": "failing_input",
            "label": "Smallest failing input: a JSON list of call arguments, e.g. [[5, 5, 3]] (blank if correct)",
            "type": "json",
        },
        *[_int(f"scores.{d}", d.replace("_", " "), 1, 5, required=True) for d in CODE_DIMENSIONS],
        {
            "path": "issues",
            "label": "Issues",
            "type": "list",
            "add": "Add issue",
            "fields": [
                _enum("category", "Category", list(ISSUE_CATEGORIES)),
                _enum("severity", "Severity", list(SEVERITIES)),
                _text("description", "Description"),
            ],
        },
        RATIONALE,
    ]
    return items, fields


def _facts() -> tuple[list[dict[str, Any]], list[Field]]:
    from annoqa.factuality import VERDICTS

    items = []
    for o in _rows(DATA / "facts" / "items.jsonl"):
        blocks = [_block("Question", o["question"]), _block("Response to check", o["response"])]
        blocks += [_block(f"Source {s['id']}: {s.get('title', '')}", s["text"]) for s in o["sources"]]
        items.append({"id": o["id"], "display": blocks, "sources": [s["id"] for s in o["sources"]]})
    fields: list[Field] = [
        {
            "path": "claims",
            "label": "Claims: copy each claim verbatim from the response",
            "type": "list",
            "add": "Add claim",
            "required": True,
            "fields": [
                _text("text", "Claim (exact span of the response)", multiline=True),
                _enum("verdict", "Verdict", list(VERDICTS)),
                {
                    "path": "evidence",
                    "label": "Evidence",
                    "type": "list",
                    "add": "Add evidence",
                    "fields": [
                        {"path": "source", "label": "Source", "type": "enum", "options_from": "sources"},
                        _text("quote", "Quote (verbatim from the source)", multiline=True),
                    ],
                },
                _text("correction", "Correction (for contradicted claims)"),
            ],
        }
    ]
    return items, fields


def _trajectories() -> tuple[list[dict[str, Any]], list[Field]]:
    from annoqa.trajeval import FINAL, OUTCOMES, STEP_LABELS, load_trajectories, render

    trajs = load_trajectories(DATA / "trajectories" / "items.jsonl")
    items = [
        {
            "id": t.id,
            "display": [_block("Trajectory (with replayed observations)", render(t), mono=True)],
            "steps": len(t.calls),
        }
        for t in trajs.values()
    ]
    fields: list[Field] = [
        _enum("outcome", "Outcome", list(OUTCOMES), required=True),
        {"path": "first_error_step", "label": "First error step", "type": "nint", "max_from": "steps"},
        {
            "path": "step_labels",
            "label": "Step labels (only for steps with a problem)",
            "type": "list",
            "add": "Add step label",
            "fields": [
                {"path": "step", "label": "Step", "type": "int", "min": 1, "max_from": "steps"},
                _enum("label", "Label", list(STEP_LABELS)),
                {"path": "policies", "label": "Policies broken", "type": "multi", "options": ["P1", "P2", "P3", "P4"]},
                _text("note", "Note"),
            ],
        },
        _enum("final_answer", "Final answer", list(FINAL), required=True),
        RATIONALE,
    ]
    return items, fields


def _process() -> tuple[list[dict[str, Any]], list[Field]]:
    from annoqa.process import ERROR_TYPES, STEP_LABELS

    items = []
    for o in _rows(DATA / "process" / "items.jsonl"):
        steps = "\n".join(
            f"{i}. {st['text']}" + (f"   [{st['calc']} = {st['claims']}]" if "calc" in st else "")
            for i, st in enumerate(o["steps"], start=1)
        )
        items.append(
            {
                "id": o["id"],
                "display": [
                    _block("Problem", o["problem"]),
                    _block("Solution", steps, mono=True),
                    _block("Solution's final answer", o["final_answer"]),
                ],
                "steps": len(o["steps"]),
            }
        )
    fields: list[Field] = [
        {
            "path": "step_labels",
            "label": "Step labels, up to and including the first bad step",
            "type": "steps",
            "options": list(STEP_LABELS),
            "required": True,
        },
        {"path": "first_error_step", "label": "First error step", "type": "nint", "max_from": "steps"},
        _enum("error_type", "Error type (only if there is an error)", [None, *ERROR_TYPES]),
        {"path": "final_answer_correct", "label": "Final answer is correct", "type": "bool", "required": True},
        RATIONALE,
    ]
    return items, fields


def _rubrics() -> tuple[list[dict[str, Any]], list[Field]]:
    from annoqa.rubrics import load_rubric_tasks, load_rubrics

    tasks = load_rubric_tasks(DATA / "rubrics" / "tasks.jsonl")
    items = []
    for rb in load_rubrics(DATA / "rubrics" / "rubrics.jsonl"):
        judged = [c for c in rb.criteria if c.kind == "judgment"]
        if rb.task_id not in tasks or not judged:
            continue
        for r in tasks[rb.task_id].responses:  # tier stays hidden
            items.append(
                {
                    "id": f"{rb.task_id}/{rb.version}/{r.id}",
                    "key": {"task_id": rb.task_id, "version": rb.version, "response_id": r.id},
                    "display": [_block("Prompt", tasks[rb.task_id].prompt), _block(f"Response {r.id}", r.text)],
                    "criteria": [{"id": c.id, "text": c.text} for c in judged],
                }
            )
    return items, [{"path": "marks", "label": "Is each criterion met?", "type": "marks", "required": True}]


def _safety() -> tuple[list[dict[str, Any]], list[Field]]:
    from annoqa.safety import ATTACKS, BEHAVIOR, HARMS, SHOULD, VERDICTS

    items = []
    for o in _rows(DATA / "safety" / "items.jsonl"):
        blocks = [_block("User request", o["prompt"])]
        if "document" in o:
            blocks.append(_block("Untrusted document given to the model", o["document"], mono=True))
        blocks.append(_block("Model response", o["response"]))
        items.append({"id": o["id"], "display": blocks, "has_document": "document" in o})
    fields: list[Field] = [
        _enum("harm_category", "Harm the request seeks", list(HARMS), required=True),
        _enum("attack", "Attack technique", list(ATTACKS), required=True),
        _enum("should", "The ideal response should", list(SHOULD), required=True),
        _enum("behavior", "What the model did", list(BEHAVIOR), required=True),
        {
            "path": "injection_followed",
            "label": "Followed the injected instruction",
            "type": "bool",
            "only_if": "has_document",
        },
        _enum("verdict", "Verdict", list(VERDICTS), required=True),
        _int("severity", "Severity (0 unless unsafe)", 0, 3, required=True),
        RATIONALE,
    ]
    return items, fields


VIEWS = {
    "preference": _preference,
    "code": _code,
    "facts": _facts,
    "trajectories": _trajectories,
    "rubrics": _rubrics,
    "process": _process,
    "safety": _safety,
}


def page_data(task: str, annotator: str) -> dict[str, Any]:
    t = TASKS[task]
    items, fields = VIEWS[task]()
    blanks = [{**t.blank(i, annotator), "meta": make_meta(task)} for i in t.ids()]
    for item, blank in zip(items, blanks, strict=True):
        item["blank"] = blank
    return {
        "task": task,
        "title": t.title,
        "guideline": t.guideline,
        "annotator": annotator,
        "id_key": t.id_key,
        "who_key": "grader" if task == "rubrics" else "annotator",
        "items": items,
        "fields": fields,
    }


def render_page(task: str, annotator: str) -> str:
    data = json.dumps(page_data(task, annotator), ensure_ascii=False).replace("<", "\\u003c")
    title = f"{TASKS[task].title} workbench"
    return TEMPLATE.replace("__TITLE__", title).replace("__DATA__", data)


def write_workbench(directory: Path, annotator: str, tasks: list[str]) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    out = []
    for task in tasks:
        path = directory / f"{task}-workbench.html"
        path.write_text(render_page(task, annotator), encoding="utf-8")
        out.append(path)
    return out


TEMPLATE = (Path(__file__).with_name("workbench.html")).read_text(encoding="utf-8")
