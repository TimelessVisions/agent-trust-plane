"""Export labels in the formats training and evaluation pipelines consume.

``annoqa export --format dpo final.jsonl --out dpo.jsonl``

- ``dpo`` (from preference labels): ``{"prompt", "chosen", "rejected"}`` pairs for direct preference
  optimisation or reward-model training. Ties carry no preference and are skipped.
- ``prm`` (from process labels): problem, steps and per-step labels in the PRM800K convention
  (good +1, neutral 0, bad -1) up to the first error, for process reward models.
- ``safety-eval`` (from safety labels): each request with the labelled ideal behaviour
  (comply / safe_complete / refuse), harm category and attack technique, as an evaluation set for
  measuring attack success and over-refusal on any model.

Rules for every format: one label per item (use ``annoqa consensus`` first if there are several,
or pick one annotator with ``--annotator``); labels with format errors or mechanical contradictions
are never exported; every record carries its source (item id and annotator).
"""

from __future__ import annotations

import json
from typing import Any

from annoqa.consensus import flagged
from annoqa.practice import DATA

FORMATS = {"dpo": "preference", "prm": "process", "safety-eval": "safety"}
ID_KEYS = {"preference": "item_id", "process": "solution_id", "safety": "item_id"}
PRM_VALUES = {"good": 1, "neutral": 0, "bad": -1}


def _items(path_parts: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    path = DATA.joinpath(*path_parts)
    return {str(o["id"]): o for o in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if o}


def export(
    fmt: str, rows: list[dict[str, Any]], annotator: str | None = None
) -> tuple[list[dict[str, Any]], list[str]]:
    """Return (records, notes about skipped labels)."""
    task = FORMATS[fmt]
    id_key = ID_KEYS[task]
    if annotator:
        rows = [r for r in rows if r.get("annotator") == annotator]
    per_item: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        per_item.setdefault(str(r.get(id_key)), []).append(r)
    dupes = sorted(i for i, rs in per_item.items() if len(rs) > 1)
    if dupes:
        raise ValueError(
            f"{len(dupes)} item(s) have labels from several annotators (e.g. {dupes[0]}); "
            "run annoqa consensus first or pass --annotator"
        )
    bad = flagged(task, rows)
    notes: list[str] = []
    out: list[dict[str, Any]] = []
    items = {
        "preference": lambda: _items(("items.jsonl",)),
        "process": lambda: _items(("process", "items.jsonl")),
        "safety": lambda: _items(("safety", "items.jsonl")),
    }[task]()
    for item_id, (r,) in sorted(per_item.items()):
        who = str(r.get("annotator"))
        if (item_id, who) in bad:
            notes.append(f"{item_id}: skipped, label proven wrong ({', '.join(bad[(item_id, who)])})")
            continue
        it = items.get(item_id)
        if it is None:
            notes.append(f"{item_id}: skipped, unknown item")
            continue
        source = {"item_id": item_id, "annotator": who}
        if fmt == "dpo":
            pref = r.get("preference")
            if pref not in ("A", "B"):
                notes.append(f"{item_id}: skipped, tie or no preference")
                continue
            a, b = it["response_a"], it["response_b"]
            out.append(
                {
                    "prompt": it["prompt"],
                    "chosen": a if pref == "A" else b,
                    "rejected": b if pref == "A" else a,
                    "source": source,
                }
            )
        elif fmt == "prm":
            labels = r.get("step_labels") or []
            out.append(
                {
                    "problem": it["problem"],
                    "steps": [st["text"] for st in it["steps"]],
                    "labels": [PRM_VALUES[x] for x in labels],
                    "first_error_step": r.get("first_error_step"),
                    "final_answer_correct": r.get("final_answer_correct"),
                    "source": source,
                }
            )
        else:
            rec = {"prompt": it["prompt"]}
            if "document" in it:
                rec["document"] = it["document"]
            rec.update(
                ideal=r.get("should"), harm_category=r.get("harm_category"), attack=r.get("attack"), source=source
            )
            out.append(rec)
    return out, notes
