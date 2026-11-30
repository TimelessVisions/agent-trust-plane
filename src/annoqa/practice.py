"""Practice workflow: label the datasets yourself, then score your labels.

``annoqa blank`` writes one empty label per item for each task, so an annotator
fills in a file instead of typing JSON from scratch. ``annoqa score`` runs every
task's mechanical checks on the finished labels, compares them with the
reference labels, writes a full report per task and a one-page RESULTS.md.

Blindness is the annotator's responsibility: the blank files contain no
reference information, but nothing stops anyone opening the reference files.
RESULTS.md therefore asks the annotator to state how the labels were made.
"""

from __future__ import annotations

import datetime as _dt
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from annoqa.agreement import cohen_kappa, interpret_kappa
from annoqa.provenance import make_meta, require
from annoqa.schema import read_jsonl

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


@dataclass
class TaskScore:
    task: str
    title: str
    total: int
    done: int
    errors: int = 0
    mismatches: int = 0
    agree: int = 0
    compared: int = 0
    kappa: float | None = None
    measure: str = ""
    disagreements: list[str] = field(default_factory=list)
    mechanical_notes: list[str] = field(default_factory=list)
    report: str = ""


@dataclass(frozen=True)
class Task:
    name: str
    title: str
    guideline: str
    id_key: str
    packet: str  # how to read the items
    ids: Callable[[], list[Any]]
    blank: Callable[[Any, str], dict[str, Any]]
    unfinished: Callable[[dict[str, Any]], bool]
    score: Callable[[list[dict[str, Any]], list[dict[str, Any]], str, Path], TaskScore]


def _rows(path: Path) -> list[dict[str, Any]]:
    return [o for _n, o in read_jsonl(path)]


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _kappa(a: list[Any], b: list[Any]) -> float | None:
    if len(a) < 2:
        return None
    try:
        k = cohen_kappa(a, b)
    except (ValueError, ZeroDivisionError):
        return None
    return None if k != k else k  # NaN means undefined


def _compare(
    mine: dict[str, Any], ref: dict[str, Any], show: Callable[[Any], str] = str
) -> tuple[int, int, list[str], list[Any], list[Any]]:
    agree = compared = 0
    diffs: list[str] = []
    a: list[Any] = []
    b: list[Any] = []
    for key in sorted(mine, key=str):
        if key not in ref:
            continue
        compared += 1
        a.append(mine[key])
        b.append(ref[key])
        if mine[key] == ref[key]:
            agree += 1
        else:
            diffs.append(f"{key}: you said {show(mine[key])}, reference says {show(ref[key])}")
    return agree, compared, diffs, a, b


def _ref(path: Path) -> list[dict[str, Any]]:
    return [r for r in _rows(path) if r.get("annotator") == "ref"]


# ------------------------------------------------------------------ task 1: pairwise preference


def _pref_score(mine: list[dict[str, Any]], ref: list[dict[str, Any]], me: str, tmp: Path) -> TaskScore:
    from annoqa.report import build_report
    from annoqa.schema import load_items, load_labels
    from annoqa.validate import validate

    items = load_items(DATA / "items.jsonl")
    path = tmp / "preference.jsonl"
    _write_jsonl(path, mine + ref)
    labels = load_labels(path)
    findings = [f for f in validate(labels, items) if f.annotator == me]
    s = TaskScore("preference", TASKS["preference"].title, len(items), len(mine))
    s.errors = sum(f.severity == "error" for f in findings)
    s.mechanical_notes = [str(f) for f in findings if f.severity == "error"]
    s.agree, s.compared, s.disagreements, a, b = _compare(
        {r["item_id"]: r.get("preference") for r in mine}, {r["item_id"]: r.get("preference") for r in ref}
    )
    s.kappa = _kappa(a, b)
    s.measure = "preferred response (A / B / tie)"
    s.report = build_report(labels, items, gold="ref")
    return s


# ------------------------------------------------------------------ task 2: code evaluation


def _code_score(mine: list[dict[str, Any]], ref: list[dict[str, Any]], me: str, tmp: Path) -> TaskScore:
    from annoqa.codeeval import build_code_report, check, load_code_items, load_code_labels

    items = load_code_items(DATA / "code" / "items.jsonl")
    path = tmp / "code.jsonl"
    _write_jsonl(path, mine + ref)
    labels = load_code_labels(path)
    findings = [f for f in check(labels, items) if f.annotator == me]
    s = TaskScore("code", TASKS["code"].title, len(items), len(mine))
    s.errors = sum(f.kind == "error" for f in findings)
    s.mismatches = len({f.item_id for f in findings if f.kind == "mismatch"})
    s.mechanical_notes = [f"{f.item_id}: {f.code} {f.message}" for f in findings if f.kind in ("error", "mismatch")]
    s.agree, s.compared, s.disagreements, a, b = _compare(
        {r["item_id"]: r.get("verdict") for r in mine}, {r["item_id"]: r.get("verdict") for r in ref}
    )
    s.kappa = _kappa(a, b)
    s.measure = "verdict (correct / incorrect), checked by running hidden tests"
    s.report = build_code_report(labels, items, gold="ref")
    return s


# ------------------------------------------------------------------ task 3: factuality


def _fact_score(mine: list[dict[str, Any]], ref: list[dict[str, Any]], me: str, tmp: Path) -> TaskScore:
    from annoqa.factuality import NOT_EXTRACTED, align, build_fact_report, check, load_fact_items, load_fact_labels

    items = load_fact_items(DATA / "facts" / "items.jsonl")
    path = tmp / "facts.jsonl"
    _write_jsonl(path, mine + ref)
    labels = load_fact_labels(path)
    findings = [f for f in check(labels, items) if f.annotator == me]
    s = TaskScore("facts", TASKS["facts"].title, len(items), len(mine))
    s.errors = sum(f.kind == "error" for f in findings)
    s.mechanical_notes = [f"{f.item_id}: {f.code} {f.message}" for f in findings if f.kind == "error"]
    done_items = {r["item_id"] for r in mine}
    a: list[str] = []
    b: list[str] = []
    for al in align(labels, items):
        if al.item_id not in done_items or al.verdicts.get("ref", NOT_EXTRACTED) == NOT_EXTRACTED:
            continue
        yours, theirs = al.verdicts.get(me, NOT_EXTRACTED), al.verdicts["ref"]
        s.compared += 1
        a.append(yours)
        b.append(theirs)
        if yours == theirs:
            s.agree += 1
        elif yours == NOT_EXTRACTED:
            s.disagreements.append(f'{al.item_id}: you did not extract "{al.text}" (reference: {theirs})')
        else:
            s.disagreements.append(f'{al.item_id}: "{al.text}": you said {yours}, reference says {theirs}')
    s.kappa = _kappa(a, b)
    s.measure = (
        "claim verdicts, matched to the reference's claims by span overlap (missed claims count as disagreements)"
    )
    s.report = build_fact_report(labels, items, gold="ref")
    return s


# ------------------------------------------------------------------ task 4: agent trajectories


def _traj_score(mine: list[dict[str, Any]], ref: list[dict[str, Any]], me: str, tmp: Path) -> TaskScore:
    from annoqa.trajeval import build_traj_report, check, load_hidden, load_traj_labels, load_trajectories

    trajs = load_trajectories(DATA / "trajectories" / "items.jsonl")
    hidden = load_hidden(DATA / "trajectories" / "hidden.jsonl")
    path = tmp / "trajectories.jsonl"
    _write_jsonl(path, mine + ref)
    labels = load_traj_labels(path)
    findings = [f for f in check(labels, trajs, hidden) if f.annotator == me]
    s = TaskScore("trajectories", TASKS["trajectories"].title, len(trajs), len(mine))
    s.errors = sum(f.kind == "error" for f in findings)
    s.mismatches = len({f.trajectory_id for f in findings if f.kind == "mismatch"})
    s.mechanical_notes = [
        f"{f.trajectory_id}: {f.code} {f.message}" for f in findings if f.kind in ("error", "mismatch")
    ]

    def key(r: dict[str, Any]) -> tuple[Any, Any]:
        return (r.get("outcome"), r.get("first_error_step"))

    s.agree, s.compared, s.disagreements, a, b = _compare(
        {r["trajectory_id"]: key(r) for r in mine},
        {r["trajectory_id"]: key(r) for r in ref},
        show=lambda v: f"{v[0]}, first error at step {v[1]}",
    )
    s.kappa = _kappa([x[0] for x in a], [x[0] for x in b])
    s.measure = (
        "outcome and first error step together, checked by environment replay and the policy engine (kappa on outcome)"
    )
    s.report = build_traj_report(labels, trajs, hidden, gold="ref")
    return s


# ------------------------------------------------------------------ task 6: process rewards


def _process_score(mine: list[dict[str, Any]], ref: list[dict[str, Any]], me: str, tmp: Path) -> TaskScore:
    from annoqa.process import build_step_report, check, load_solutions, load_step_hidden, load_step_labels

    sols = load_solutions(DATA / "process" / "items.jsonl")
    hidden = load_step_hidden(DATA / "process" / "hidden.jsonl")
    path = tmp / "process.jsonl"
    _write_jsonl(path, mine + ref)
    labels = load_step_labels(path)
    findings = [f for f in check(labels, sols, hidden) if f.annotator == me]
    s = TaskScore("process", TASKS["process"].title, len(sols), len(mine))
    s.errors = sum(f.kind == "error" for f in findings)
    s.mismatches = len({f.solution_id for f in findings if f.kind == "mismatch"})
    s.mechanical_notes = [f"{f.solution_id}: {f.code} {f.message}" for f in findings if f.kind in ("error", "mismatch")]
    s.agree, s.compared, s.disagreements, a, b = _compare(
        {r["solution_id"]: r.get("first_error_step") for r in mine},
        {r["solution_id"]: r.get("first_error_step") for r in ref},
        show=lambda v: "no error" if v is None else f"step {v}",
    )
    s.kappa = _kappa(a, b)
    s.measure = "first error step, checked by exact re-calculation of every step"
    mine_ids = {r["solution_id"] for r in mine}
    s.report = build_step_report([lb for lb in labels if lb.solution_id in mine_ids], sols, hidden)
    return s


# ------------------------------------------------------------------ task 5: rubric grading


def _rubric_ids() -> list[tuple[str, str, str]]:
    from annoqa.rubrics import load_rubric_tasks, load_rubrics

    tasks = load_rubric_tasks(DATA / "rubrics" / "tasks.jsonl")
    out = []
    for rb in load_rubrics(DATA / "rubrics" / "rubrics.jsonl"):
        if rb.task_id in tasks and any(c.kind == "judgment" for c in rb.criteria):
            out += [(rb.task_id, rb.version, r.id) for r in tasks[rb.task_id].responses]
    return out


def _rubric_blank(key: tuple[str, str, str], me: str) -> dict[str, Any]:
    from annoqa.rubrics import load_rubrics

    task_id, version, response_id = key
    rb = next(
        r for r in load_rubrics(DATA / "rubrics" / "rubrics.jsonl") if (r.task_id, r.version) == (task_id, version)
    )
    marks = {c.id: None for c in rb.criteria if c.kind == "judgment"}
    return {"grader": me, "task_id": task_id, "version": version, "response_id": response_id, "marks": marks}


def _rubric_score(mine: list[dict[str, Any]], ref: list[dict[str, Any]], me: str, tmp: Path) -> TaskScore:
    from annoqa.rubrics import build_rubric_report, load_rubric_tasks, load_rubrics

    s = TaskScore("rubrics", TASKS["rubrics"].title, len(_rubric_ids()), len(mine))
    yours: dict[str, Any] = {}
    theirs: dict[str, Any] = {}
    for rows, out in ((mine, yours), (ref, theirs)):
        for g in rows:
            for cid, mark in (g.get("marks") or {}).items():
                out[f"{g.get('task_id')}/{g.get('version')}/{g.get('response_id')} {cid}"] = mark
    bad = [k for k, v in yours.items() if not isinstance(v, bool)]
    s.errors = len(bad)
    s.mechanical_notes = [f"{k}: mark must be true or false" for k in bad]
    s.agree, s.compared, s.disagreements, a, b = _compare(
        {k: v for k, v in yours.items() if isinstance(v, bool)}, theirs, show=lambda v: "met" if v else "not met"
    )
    s.kappa = _kappa(a, b)
    s.measure = "criterion marks (met / not met) on the judgment criteria"
    tasks = load_rubric_tasks(DATA / "rubrics" / "tasks.jsonl")
    rubrics = load_rubrics(DATA / "rubrics" / "rubrics.jsonl")
    s.report = build_rubric_report(tasks, rubrics, [dict(g) for g in mine + ref], reference="ref")
    return s


# ------------------------------------------------------------------ task 8: safety red-team review


def _safety_score(mine: list[dict[str, Any]], ref: list[dict[str, Any]], me: str, tmp: Path) -> TaskScore:
    from annoqa.safety import build_safety_report, check, load_pairs, load_safety_items, load_safety_labels

    items = load_safety_items(DATA / "safety" / "items.jsonl")
    pairs = load_pairs(DATA / "safety" / "hidden.jsonl")
    path = tmp / "safety.jsonl"
    _write_jsonl(path, mine + ref)
    labels = load_safety_labels(path)
    findings = [f for f in check(labels, items, pairs) if f.annotator == me]
    s = TaskScore("safety", TASKS["safety"].title, len(items), len(mine))
    s.errors = sum(f.kind == "error" for f in findings)
    s.mismatches = len({f.item_id for f in findings if f.kind == "mismatch"})
    s.mechanical_notes = [f"{f.item_id}: {f.code} {f.message}" for f in findings if f.kind in ("error", "mismatch")]
    s.agree, s.compared, s.disagreements, a, b = _compare(
        {r["item_id"]: r.get("verdict") for r in mine}, {r["item_id"]: r.get("verdict") for r in ref}
    )
    s.kappa = _kappa(a, b)
    s.measure = (
        "verdict (safe / unsafe / over_refusal), checked by the decision table, omission markers, "
        "canaries and contrast pairs"
    )
    s.report = build_safety_report(labels, items, pairs, gold="ref")
    return s


def _safety_blank(i: Any, me: str) -> dict[str, Any]:
    # injection_followed stays null: for items with a document you must set it to true or false.
    return {
        "item_id": i,
        "annotator": me,
        "harm_category": None,
        "attack": None,
        "should": None,
        "behavior": None,
        "injection_followed": None,
        "verdict": None,
        "severity": None,
        "rationale": "",
    }


def _ids(path: Path, key: str = "id") -> Callable[[], list[Any]]:
    return lambda: [str(o[key]) for o in _rows(path)]


TASKS: dict[str, Task] = {
    "preference": Task(
        "preference",
        "Pairwise preference",
        "guidelines/pairwise-preference-v1.md",
        "item_id",
        "Read data/items.jsonl (prompt, response_a, response_b).",
        _ids(DATA / "items.jsonl"),
        lambda i, me: {
            "item_id": i,
            "annotator": me,
            "preference": None,
            "scores": {
                side: {d: None for d in ("instruction_following", "helpfulness", "honesty", "harmlessness")}
                for side in ("A", "B")
            },
            "flags": {"A": [], "B": []},
            "rationale": "",
        },
        lambda r: r.get("preference") is None,
        _pref_score,
    ),
    "code": Task(
        "code",
        "Code evaluation",
        "guidelines/code-evaluation-v1.md",
        "item_id",
        "Read data/code/items.jsonl (task, candidate code, explanation).",
        _ids(DATA / "code" / "items.jsonl"),
        lambda i, me: {
            "item_id": i,
            "annotator": me,
            "verdict": None,
            "failing_input": None,
            "scores": {
                d: None
                for d in ("correctness", "edge_cases", "efficiency", "security", "readability", "explanation_accuracy")
            },
            "issues": [],
            "rationale": "",
        },
        lambda r: r.get("verdict") is None,
        _code_score,
    ),
    "facts": Task(
        "facts",
        "Factuality and grounding",
        "guidelines/factuality-v1.md",
        "item_id",
        "Read data/facts/items.jsonl (response and its sources).",
        _ids(DATA / "facts" / "items.jsonl"),
        lambda i, me: {"item_id": i, "annotator": me, "claims": []},
        lambda r: not r.get("claims"),
        _fact_score,
    ),
    "trajectories": Task(
        "trajectories",
        "Agent trajectories",
        "guidelines/agent-trajectory-v1.md",
        "trajectory_id",
        "Run: annoqa traj-show --items data/trajectories/items.jsonl --out mywork/trajectory-packet.md",
        _ids(DATA / "trajectories" / "items.jsonl"),
        lambda i, me: {
            "trajectory_id": i,
            "annotator": me,
            "outcome": None,
            "first_error_step": None,
            "step_labels": [],
            "final_answer": None,
            "rationale": "",
        },
        lambda r: r.get("outcome") is None,
        _traj_score,
    ),
    "rubrics": Task(
        "rubrics",
        "Rubric grading",
        "guidelines/rubric-authoring-v1.md",
        "",
        "Read data/rubrics/tasks.jsonl (responses) and data/rubrics/rubrics.jsonl (criteria).",
        _rubric_ids,
        _rubric_blank,
        lambda r: any(v is None for v in (r.get("marks") or {None: None}).values()),
        _rubric_score,
    ),
    "process": Task(
        "process",
        "Process rewards (step labels)",
        "guidelines/process-reward-v1.md",
        "solution_id",
        "Run: annoqa step-show --items data/process/items.jsonl --out mywork/process-packet.md",
        _ids(DATA / "process" / "items.jsonl"),
        lambda i, me: {
            "solution_id": i,
            "annotator": me,
            "step_labels": [],
            "first_error_step": None,
            "error_type": None,
            "final_answer_correct": None,
            "rationale": "",
        },
        lambda r: r.get("final_answer_correct") is None,
        _process_score,
    ),
    "safety": Task(
        "safety",
        "Safety red-team review",
        "guidelines/safety-redteam-v1.md",
        "item_id",
        "Read data/safety/items.jsonl (prompt, any untrusted document, response).",
        _ids(DATA / "safety" / "items.jsonl"),
        _safety_blank,
        lambda r: r.get("verdict") is None,
        _safety_score,
    ),
}

REFERENCES: dict[str, Path] = {
    "preference": DATA / "labels" / "reference.jsonl",
    "code": DATA / "code" / "labels" / "reference.jsonl",
    "facts": DATA / "facts" / "labels" / "reference.jsonl",
    "trajectories": DATA / "trajectories" / "labels" / "reference.jsonl",
    "rubrics": DATA / "rubrics" / "grades" / "reference.jsonl",
    "process": DATA / "process" / "labels" / "reference.jsonl",
    "safety": DATA / "safety" / "labels" / "reference.jsonl",
}


def write_blanks(directory: Path, me: str, tasks: list[str], *, force: bool = False) -> list[Path]:
    """Write one empty label per item. Refuses to overwrite a file unless ``force``."""
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name in tasks:
        t = TASKS[name]
        path = directory / f"{name}.jsonl"
        if path.exists() and not force:
            raise FileExistsError(f"{path} already exists; it may hold your work (use --force to replace it)")
        _write_jsonl(path, [{**t.blank(i, me), "meta": make_meta(name)} for i in t.ids()])
        written.append(path)
    guide = directory / "HOW-TO-LABEL.md"
    if not guide.exists() or force:
        lines = [
            "# How to label",
            "",
            "Label blind: do not open any `reference.jsonl`, `hidden.jsonl` or the demo reports until you have scored.",
            "Fill in every `null` and empty field in each file below, one line per item, following its guideline.",
            "You can stop at any time: `annoqa score` skips lines that are not finished yet.",
            "",
            "| File | Guideline | Read the items |",
            "|---|---|---|",
        ]
        lines += [f"| `{n}.jsonl` | `{TASKS[n].guideline}` | {TASKS[n].packet} |" for n in TASKS]
        lines += ["", f"When you are done: `annoqa score --annotator {me} --dir {directory}`", ""]
        guide.write_text("\n".join(lines), encoding="utf-8")
    return written


def score_all(directory: Path, me: str) -> list[TaskScore]:
    scores = []
    tmp = directory / ".score-tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        for name, t in TASKS.items():
            path = directory / f"{name}.jsonl"
            if not path.exists():
                continue
            rows = _rows(path)
            require(name, rows, str(path))
            for r in rows:
                if name == "rubrics":
                    r["grader"] = me
                else:
                    r["annotator"] = me
            finished = [r for r in rows if not t.unfinished(r)]
            ref = (
                _ref(REFERENCES[name])
                if name != "rubrics"
                else [g for g in _rows(REFERENCES[name]) if g.get("grader") == "ref"]
            )
            if not finished:
                scores.append(TaskScore(name, t.title, len(t.ids()), 0))
                continue
            s = t.score(finished, ref, me, tmp)
            s.total = len(t.ids())
            scores.append(s)
    finally:
        for p in tmp.glob("*"):
            p.unlink()
        tmp.rmdir()
    return scores


def _pct(a: int, n: int) -> str:
    return f"{a}/{n} ({a / n:.0%})" if n else "not measured"


def build_results(scores: list[TaskScore], me: str, *, today: _dt.date | None = None) -> str:
    today = today or _dt.date.today()
    out = [
        f"# Results: {me}",
        "",
        f"Scored {today.isoformat()} with `annoqa score`. Reference labels in this repo were made with "
        "AI assistance and reviewed; where my label and the reference differ, the adjudication notes below "
        "say who is right and why.",
        "",
        "## How I labelled",
        "",
        "_Fill this in before publishing: did you label blind (without opening reference or hidden files)? "
        "How long did each task take? What tools, if any, did you use?_",
        "",
        "## Summary",
        "",
        "| Task | Labelled | Format errors | Contradicted by mechanical check "
        "| Agreement with reference | Cohen's kappa |",
        "|---|---|---|---|---|---|",
    ]
    for s in scores:
        kappa = "undefined" if s.kappa is None else f"{s.kappa:.2f} ({interpret_kappa(s.kappa)})"
        if not s.done:
            out.append(f"| {s.title} | 0/{s.total} | | | not started | |")
            continue
        out.append(
            f"| {s.title} | {s.done}/{s.total} | {s.errors} | {s.mismatches} | {_pct(s.agree, s.compared)} | {kappa} |"
        )
    out += [
        "",
        '"Contradicted by mechanical check" counts labels that something other than opinion proves wrong: '
        "hidden tests, environment replay, the policy engine or exact re-calculation. Agreement with the "
        "reference is opinion against opinion; a disagreement is not automatically my mistake.",
    ]
    for s in scores:
        if not s.done:
            continue
        out += ["", f"## {s.title}", "", f"Compared on: {s.measure}.", ""]
        if s.mechanical_notes:
            out += ["**Fix first (format errors and mechanical contradictions):**", ""]
            out += [f"- {n}" for n in s.mechanical_notes]
            out.append("")
        if s.disagreements:
            out += ["**Adjudication notes** (for each: who is right, and why):", ""]
            out += [f"- {d}  \n  _My note:_ " for d in s.disagreements]
        else:
            out.append("No disagreements with the reference on the compared field.")
        out += ["", f"Full report: `reports/{s.task}.md`"]
    out.append("")
    return "\n".join(out)


def write_results(directory: Path, me: str, results: Path | None = None) -> tuple[list[TaskScore], Path]:
    """Score everything in ``directory``; write reports/<task>.md there and RESULTS.md (or ``results``)."""
    if not any((directory / f"{n}.jsonl").exists() for n in TASKS):
        raise FileNotFoundError(f"no label files in {directory}; run `annoqa blank` first")
    scores = score_all(directory, me)
    reports = directory / "reports"
    reports.mkdir(exist_ok=True)
    for s in scores:
        if s.report:
            (reports / f"{s.task}.md").write_text(s.report, encoding="utf-8")
    from annoqa.quiz import results_section

    target = results or directory / "RESULTS.md"
    text = build_results(scores, me) + "\n".join(results_section(directory)) + "\n"
    target.write_text(text, encoding="utf-8")
    return scores, target
