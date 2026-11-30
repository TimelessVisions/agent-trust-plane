"""Consensus and adjudication: turn several annotators' labels into one final dataset.

``annoqa consensus --task code a.jsonl b.jsonl c.jsonl --out final.jsonl`` takes a vote per
item on the task's key field (the verdict, the outcome, the first error step...). Two rules make it
more than a vote:

1. **Proven-wrong labels do not vote.** A label with a format error, or one that a mechanical
   check contradicts (hidden tests, replay, exact arithmetic, canaries...), is set aside.
2. **No majority means a person decides.** Items without a strict majority go to an adjudication
   log. A decisions file (``{"id", "choose", "note"}`` per line) resolves them, and every decision
   is recorded in the output.

Each output row is the full label of one annotator who holds the winning value, plus a
``consensus`` block recording the method, the votes and who was set aside. Factuality is not
supported: its claims are aligned by text span, so use its adjudication report instead.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from annoqa.practice import DATA

KEYS: dict[str, tuple[str, Callable[[dict[str, Any]], Any]]] = {
    "preference": ("item_id", lambda r: r.get("preference")),
    "code": ("item_id", lambda r: r.get("verdict")),
    "trajectories": ("trajectory_id", lambda r: (r.get("outcome"), r.get("first_error_step"))),
    "process": ("solution_id", lambda r: (r.get("first_error_step"), r.get("final_answer_correct"))),
    "safety": ("item_id", lambda r: (r.get("should"), r.get("verdict"))),
}
SUPPORTED = tuple(KEYS)


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def flagged(task: str, rows: list[dict[str, Any]]) -> dict[tuple[str, str], list[str]]:
    """(item id, annotator) -> rule codes for labels with a format error or a mechanical contradiction."""
    tmp = Path(tempfile.mkdtemp())
    path = tmp / "labels.jsonl"
    _write(path, rows)
    out: dict[tuple[str, str], list[str]] = {}
    try:
        if task == "preference":
            from annoqa.schema import load_items, load_labels
            from annoqa.validate import validate

            for fv in validate(load_labels(path), load_items(DATA / "items.jsonl")):
                if fv.severity == "error":
                    out.setdefault((fv.item_id, fv.annotator), []).append(fv.code)
        elif task == "code":
            from annoqa.codeeval import check as code_check
            from annoqa.codeeval import load_code_items, load_code_labels

            for fc in code_check(load_code_labels(path), load_code_items(DATA / "code" / "items.jsonl")):
                if fc.kind in ("error", "mismatch"):
                    out.setdefault((fc.item_id, fc.annotator), []).append(fc.code)
        elif task == "trajectories":
            from annoqa.trajeval import check as traj_check
            from annoqa.trajeval import load_hidden, load_traj_labels, load_trajectories

            trajs = load_trajectories(DATA / "trajectories" / "items.jsonl")
            hidden = load_hidden(DATA / "trajectories" / "hidden.jsonl")
            for ft in traj_check(load_traj_labels(path), trajs, hidden):
                if ft.kind in ("error", "mismatch"):
                    out.setdefault((ft.trajectory_id, ft.annotator), []).append(ft.code)
        elif task == "process":
            from annoqa.process import check as step_check
            from annoqa.process import load_solutions, load_step_hidden, load_step_labels

            sols = load_solutions(DATA / "process" / "items.jsonl")
            hidden = load_step_hidden(DATA / "process" / "hidden.jsonl")
            for fp in step_check(load_step_labels(path), sols, hidden):
                if fp.kind in ("error", "mismatch"):
                    out.setdefault((fp.solution_id, fp.annotator), []).append(fp.code)
        elif task == "safety":
            from annoqa.safety import check as safety_check
            from annoqa.safety import load_pairs, load_safety_items, load_safety_labels

            items = load_safety_items(DATA / "safety" / "items.jsonl")
            pairs = load_pairs(DATA / "safety" / "hidden.jsonl")
            for fs in safety_check(load_safety_labels(path), items, pairs):
                if fs.kind in ("error", "mismatch"):
                    out.setdefault((fs.item_id, fs.annotator), []).append(fs.code)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def build_consensus(
    task: str, rows: list[dict[str, Any]], decisions: list[dict[str, Any]] | None = None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (final labels, unresolved items). Each unresolved item lists the competing labels."""
    id_key, key_of = KEYS[task]
    bad = flagged(task, rows)
    chosen = {str(d["id"]): d for d in decisions or []}
    by_item: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_item.setdefault(str(r.get(id_key)), []).append(r)
    final, unresolved = [], []
    for item_id in sorted(by_item):
        labels = sorted(by_item[item_id], key=lambda r: str(r.get("annotator")))
        voters = [r for r in labels if (item_id, str(r.get("annotator"))) not in bad]
        set_aside = {
            str(r.get("annotator")): bad[(item_id, str(r.get("annotator")))] for r in labels if r not in voters
        }
        votes = Counter(json.dumps(key_of(r)) for r in voters)
        ranked = votes.most_common()
        record: dict[str, Any] = {
            "votes": {str(r.get("annotator")): key_of(r) for r in voters},
            "set_aside": set_aside,
        }
        if item_id in chosen:
            d = chosen[item_id]
            pick = next((r for r in labels if r.get("annotator") == d.get("choose")), None)
            if pick is None:
                raise ValueError(f"decision for {item_id}: no label from annotator {d.get('choose')!r}")
            record.update(method="adjudicated", source=pick["annotator"], note=str(d.get("note", "")))
        elif ranked and ranked[0][1] * 2 > len(voters):
            winner = ranked[0][0]
            pick = next(r for r in voters if json.dumps(key_of(r)) == winner)
            if len(voters) == 1 and set_aside:
                method = "only_valid_label"
            else:
                method = "unanimous" if len(ranked) == 1 else "majority"
            record.update(method=method, source=pick["annotator"])
        else:
            unresolved.append({"id": item_id, **record})
            continue
        final.append({**pick, "annotator": "consensus", "consensus": record})
    return final, unresolved


def adjudication_log(task: str, final: list[dict[str, Any]], unresolved: list[dict[str, Any]]) -> str:
    methods = Counter(r["consensus"]["method"] for r in final)
    n_aside = sum(len(r["consensus"]["set_aside"]) for r in final) + sum(len(u["set_aside"]) for u in unresolved)
    lines = [
        f"# Consensus: {task}",
        "",
        f"- Final labels: {len(final)} ({', '.join(f'{k} {v}' for k, v in sorted(methods.items())) or 'none'})",
        f"- Waiting for adjudication: {len(unresolved)}",
        f"- Labels set aside as proven wrong: {n_aside}",
        "",
    ]
    if unresolved:
        lines += [
            "## Needs a decision",
            "",
            'Add one line per item to a decisions file: `{"id": "...", "choose": "<annotator>", "note": "why"}`.',
            "",
        ]
        for u in unresolved:
            votes = ", ".join(f"{a}: {v}" for a, v in u["votes"].items()) or "no valid votes"
            aside = ", ".join(f"{a} ({'/'.join(c)})" for a, c in u["set_aside"].items())
            lines.append(f"- **{u['id']}**: {votes}" + (f"; set aside: {aside}" if aside else ""))
        lines.append("")
    decided = [r for r in final if r["consensus"]["method"] == "adjudicated"]
    if decided:
        lines += ["## Adjudicated", ""]
        id_key = KEYS[task][0]
        lines += [f"- **{r[id_key]}**: chose {r['consensus']['source']}. {r['consensus']['note']}" for r in decided]
        lines.append("")
    return "\n".join(lines)
