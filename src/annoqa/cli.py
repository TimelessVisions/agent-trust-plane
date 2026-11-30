"""Command line: ``annoqa validate`` and ``annoqa report``.

Exit codes: 0 = clean, 1 = validation errors found, 2 = usage or input error.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from annoqa.report import build_report
from annoqa.schema import Label, LoadError, load_items, load_labels
from annoqa.validate import validate


def main(argv: list[str] | None = None) -> int:
    from annoqa import __version__

    parser = argparse.ArgumentParser(prog="annoqa", description="Annotation quality control for AI training data.")
    parser.add_argument("--version", action="version", version=f"annoqa {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="check label files against the schema and consistency rules")
    p_val.add_argument("--items", type=Path, required=True)
    p_val.add_argument("labels", type=Path, nargs="+")
    p_val.add_argument("--strict", action="store_true", help="treat warnings as failures too")

    p_rep = sub.add_parser("report", help="agreement, gold accuracy and adjudication queue as Markdown")
    p_rep.add_argument("--items", type=Path, required=True)
    p_rep.add_argument("labels", type=Path, nargs="+")
    p_rep.add_argument("--gold", help="annotator id whose labels are the reference")
    p_rep.add_argument("--out", type=Path, help="write the report here instead of stdout")

    p_code = sub.add_parser("code-check", help="check code-evaluation labels against hidden tests and write a report")
    p_code.add_argument("--items", type=Path, required=True)
    p_code.add_argument("labels", type=Path, nargs="+")
    p_code.add_argument("--gold", help="annotator id whose scores are the reference")
    p_code.add_argument("--out", type=Path, help="write the report here instead of stdout")

    p_fact = sub.add_parser("fact-check", help="check claim-level factuality labels against the sources and report")
    p_fact.add_argument("--items", type=Path, required=True)
    p_fact.add_argument("labels", type=Path, nargs="+")
    p_fact.add_argument("--gold", help="annotator id whose claims are the reference")
    p_fact.add_argument("--out", type=Path, help="write the report here")

    p_ts = sub.add_parser("traj-show", help="render trajectories with replayed observations for annotators")
    p_ts.add_argument("--items", type=Path, required=True)
    p_ts.add_argument("--out", type=Path, help="write the packet here instead of stdout")

    p_tc = sub.add_parser("traj-check", help="check trajectory labels against replay and the policy engine")
    p_tc.add_argument("--items", type=Path, required=True)
    p_tc.add_argument("--hidden", type=Path, help="hidden ground truth (final-answer faithfulness)")
    p_tc.add_argument("labels", type=Path, nargs="+")
    p_tc.add_argument("--gold", help="annotator id treated as reference")
    p_tc.add_argument("--out", type=Path, help="write the report here")

    p_rb = sub.add_parser("rubric-eval", help="lint rubrics and measure validity, hack resistance and reliability")
    p_rb.add_argument("--tasks", type=Path, required=True)
    p_rb.add_argument("--rubrics", type=Path, required=True)
    p_rb.add_argument("grades", type=Path, nargs="*")
    p_rb.add_argument("--reference", default="ref", help="grader whose marks produce the scores")
    p_rb.add_argument("--out", type=Path, help="write the report here")

    p_ss = sub.add_parser("step-show", help="render worked solutions for step-level annotation")
    p_ss.add_argument("--items", type=Path, required=True)
    p_ss.add_argument("--out", type=Path)
    p_sc = sub.add_parser("step-check", help="check step-level (process-reward) labels")
    p_sc.add_argument("--items", type=Path, required=True)
    p_sc.add_argument("--hidden", type=Path)
    p_sc.add_argument("labels", type=Path, nargs="+")
    p_sc.add_argument("--out", type=Path)

    p_ja = sub.add_parser("judge-audit", help="audit LLM judges against human gold with bias probes")
    p_ja.add_argument("--items", type=Path, required=True)
    p_ja.add_argument("--gold", type=Path, required=True, help="label file holding the human preferences")
    p_ja.add_argument("--gold-annotator", default="ref")
    p_ja.add_argument("--judge", action="append", default=[], help="reference judge name or cmd:<command>")
    p_ja.add_argument("--run", type=Path, action="append", default=[], help="recorded judge run (JSONL) to include")
    p_ja.add_argument("--record", type=Path, help="directory to save each judge's verdicts for reproducibility")
    p_ja.add_argument("--out", type=Path)

    p_sf = sub.add_parser(
        "safety-check", help="check safety red-team labels and report attack success and over-refusal"
    )
    p_sf.add_argument("--items", type=Path, required=True)
    p_sf.add_argument("--hidden", type=Path, help="contrast-pair design")
    p_sf.add_argument("labels", type=Path, nargs="+")
    p_sf.add_argument("--gold", help="annotator whose labels give the model metrics")
    p_sf.add_argument("--out", type=Path)

    p_bl = sub.add_parser("blank", help="write empty label files so you can label every task yourself")
    p_bl.add_argument("--annotator", required=True, help="your annotator id")
    p_bl.add_argument("--dir", type=Path, default=Path("mywork"))
    p_bl.add_argument("--task", action="append", help="only this task (repeatable); default: all")
    p_bl.add_argument("--force", action="store_true", help="replace existing files (destroys their labels)")
    p_sc2 = sub.add_parser("score", help="check your finished labels and write RESULTS.md with per-task reports")
    p_sc2.add_argument("--annotator", required=True)
    p_sc2.add_argument("--dir", type=Path, default=Path("mywork"))
    p_sc2.add_argument("--out", type=Path, help="where to write RESULTS.md (default: <dir>/RESULTS.md)")

    p_wb = sub.add_parser("workbench", help="write a labelling page per task (open in a browser, export JSONL)")
    p_wb.add_argument("--annotator", required=True)
    p_wb.add_argument("--dir", type=Path, default=Path("mywork"))
    p_wb.add_argument("--task", action="append", help="only this task (repeatable); default: all")

    p_dc = sub.add_parser("datacards", help="regenerate data/DATACARDS.md from the data")
    p_dc.add_argument("--check", action="store_true", help="fail if the committed data cards are out of date")

    p_qz = sub.add_parser("quiz", help="take a task's guideline quiz before labelling")
    p_qz.add_argument("--task", required=True)
    p_qz.add_argument("--annotator", required=True)
    p_qz.add_argument("--dir", type=Path, default=Path("mywork"))
    p_qz.add_argument("--answers", help="comma-separated option numbers, e.g. 2,1,3,2 (skips the prompts)")

    sub.add_parser("demo", help="run every checker on the shipped data and print a one-screen summary")

    p_cn = sub.add_parser("consensus", help="merge several annotators' labels; proven-wrong labels do not vote")
    p_cn.add_argument("--task", required=True)
    p_cn.add_argument("labels", type=Path, nargs="+")
    p_cn.add_argument("--decisions", type=Path, help="JSONL of adjudication decisions: id, choose, note")
    p_cn.add_argument("--out", type=Path, required=True, help="where to write the final labels (JSONL)")
    p_cn.add_argument("--log", type=Path, help="where to write the adjudication log (Markdown)")

    p_mo = sub.add_parser(
        "monitor", help="flag accuracy drift, straightlining and rushed rationales in one annotator's labels"
    )
    p_mo.add_argument("--task", required=True)
    p_mo.add_argument("labels", type=Path)
    p_mo.add_argument("--annotator", required=True)
    p_mo.add_argument("--out", type=Path, help="write the report here (Markdown)")

    p_ex = sub.add_parser("export", help="export labels as training/eval data: dpo, prm or safety-eval")
    p_ex.add_argument("--format", required=True, choices=["dpo", "prm", "safety-eval"])
    p_ex.add_argument("labels", type=Path, nargs="+")
    p_ex.add_argument("--annotator", help="use only this annotator's labels")
    p_ex.add_argument("--out", type=Path, required=True)

    p_sc3 = sub.add_parser("schema", help="print, write or check the JSON Schemas for label files")
    p_sc3.add_argument("--task", help="print this task's schema, or validate files against it")
    p_sc3.add_argument("files", type=Path, nargs="*", help="label files to validate (with --task)")
    p_sc3.add_argument("--write", action="store_true", help="regenerate schemas/*.schema.json")
    p_sc3.add_argument("--check", action="store_true", help="fail if schemas/ is out of date")

    p_mg = sub.add_parser("migrate", help="upgrade label files to label format 2 (adds a provenance block)")
    p_mg.add_argument("--task", required=True)
    p_mg.add_argument("files", type=Path, nargs="+")
    p_mg.add_argument("--in-place", action="store_true", help="rewrite the files")
    p_mg.add_argument("--out", type=Path, help="write one migrated file here (single input only)")

    args = parser.parse_args(argv)
    if args.command == "migrate":
        return _migrate(args)
    if args.command == "schema":
        return _schema(args)
    if args.command == "export":
        return _export(args)
    if args.command == "monitor":
        return _monitor(args)
    if args.command == "consensus":
        return _consensus(args)
    if args.command == "demo":
        from annoqa.demo import run_demo

        text, ok = run_demo()
        print(text)
        return 0 if ok else 1
    if args.command == "quiz":
        return _quiz(args)
    if args.command == "datacards":
        return _datacards(args)
    if args.command == "workbench":
        return _workbench(args)
    if args.command in ("blank", "score"):
        return _practice(args)
    if args.command == "safety-check":
        return _safety(args)
    if args.command == "judge-audit":
        return _judge(args)
    if args.command in ("step-show", "step-check"):
        return _steps(args)
    if args.command == "rubric-eval":
        return _rubric(args)
    if args.command in ("traj-show", "traj-check"):
        return _traj(args)
    if args.command == "code-check":
        return _code_check(args)
    if args.command == "fact-check":
        return _fact_check(args)
    try:
        items = load_items(args.items)
        labels: list[Label] = []
        for path in args.labels:
            labels += load_labels(path)
    except (OSError, LoadError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.command == "validate":
        findings = validate(labels, items)
        for f in findings:
            print(f"{f.severity}: {f}")
        n_err = sum(f.severity == "error" for f in findings)
        n_warn = len(findings) - n_err
        print(f"{len(labels)} label(s): {n_err} error(s), {n_warn} warning(s)")
        return 1 if n_err or (args.strict and n_warn) else 0

    report = build_report(labels, items, gold=args.gold)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(report)
    return 0


def _safety(args: argparse.Namespace) -> int:
    from annoqa.safety import build_safety_report, check, load_pairs, load_safety_items, load_safety_labels

    try:
        items = load_safety_items(args.items)
        pairs = load_pairs(args.hidden)
        labels = [lb for path in args.labels for lb in load_safety_labels(path)]
    except (OSError, LoadError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    findings = check(labels, items, pairs)
    for f in findings:
        print(f"{f.kind}: {f.where}: {f.code} [{f.annotator} / {f.item_id}] {f.message}")
    if args.out:
        args.out.write_text(build_safety_report(labels, items, pairs, gold=args.gold), encoding="utf-8")
        print(f"wrote {args.out}")
    n_err = sum(f.kind == "error" for f in findings)
    print(f"{len(labels)} label(s): {n_err} error(s), {sum(f.kind == 'mismatch' for f in findings)} mismatch(es)")
    return 1 if n_err else 0


def _migrate(args: argparse.Namespace) -> int:
    from annoqa.provenance import GUIDELINES, migrate
    from annoqa.schema import read_jsonl

    if args.task not in GUIDELINES:
        print(f"error: --task must be one of {', '.join(GUIDELINES)}", file=sys.stderr)
        return 2
    if args.in_place == bool(args.out) or (args.out and len(args.files) != 1):
        print("error: use either --in-place, or --out with exactly one input file", file=sys.stderr)
        return 2
    for path in args.files:
        try:
            rows, changed = migrate(args.task, [o for _n, o in read_jsonl(path)])
        except (OSError, LoadError, ValueError) as exc:
            print(f"error: {path}: {exc}", file=sys.stderr)
            return 2
        target = path if args.in_place else args.out
        target.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"{path}: {changed} of {len(rows)} label(s) migrated -> {target}")
    return 0


def _schema(args: argparse.Namespace) -> int:
    from annoqa.schemas import build_schemas, schemas_current, validate_file, write_schemas

    if args.write:
        for path in write_schemas():
            print(f"wrote {path}")
        return 0
    if args.check:
        stale = schemas_current()
        if stale:
            print(f"error: out of date: {', '.join(stale)}; run `annoqa schema --write`", file=sys.stderr)
            return 1
        print("schemas/ is up to date")
        return 0
    schemas = build_schemas()
    if args.task not in schemas:
        print(f"error: --task must be one of {', '.join(schemas)}", file=sys.stderr)
        return 2
    if not args.files:
        print(json.dumps(schemas[args.task], indent=2))
        return 0
    bad = 0
    for path in args.files:
        try:
            problems = validate_file(args.task, path)
        except (OSError, ValueError) as exc:
            print(f"error: {path}: {exc}", file=sys.stderr)
            return 2
        bad += len(problems)
        for p in problems:
            print(f"{path}: {p}")
    print(f"{len(args.files)} file(s): {bad} schema problem(s)")
    return 1 if bad else 0


def _export(args: argparse.Namespace) -> int:
    from annoqa.export import FORMATS, export
    from annoqa.provenance import require
    from annoqa.schema import read_jsonl

    try:
        rows = []
        for path in args.labels:
            part = [o for _n, o in read_jsonl(path)]
            require(FORMATS[args.format], part, str(path))
            rows += part
        records, notes = export(args.format, rows, args.annotator)
    except (OSError, LoadError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    for n in notes:
        print(n)
    print(f"wrote {len(records)} record(s) to {args.out}; skipped {len(notes)}")
    return 0


def _monitor(args: argparse.Namespace) -> int:
    from annoqa.consensus import SUPPORTED
    from annoqa.monitor import load_rows, monitor, monitor_report

    if args.task not in SUPPORTED:
        print(f"error: monitor supports {', '.join(SUPPORTED)}", file=sys.stderr)
        return 2
    try:
        rows = load_rows(args.labels)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    signals = monitor(args.task, rows, args.annotator)
    n = sum(r.get("annotator") == args.annotator for r in rows)
    report = monitor_report(args.task, args.annotator, signals, n)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
    print(report)
    return 1 if any(s.status == "FLAG" for s in signals) else 0


def _consensus(args: argparse.Namespace) -> int:
    from annoqa.consensus import SUPPORTED, adjudication_log, build_consensus
    from annoqa.provenance import require
    from annoqa.schema import read_jsonl

    if args.task not in SUPPORTED:
        print(f"error: consensus supports {', '.join(SUPPORTED)}", file=sys.stderr)
        return 2
    try:
        rows = []
        for path in args.labels:
            part = [o for _n, o in read_jsonl(path)]
            require(args.task, part, str(path))
            rows += part
        decisions = [o for _n, o in read_jsonl(args.decisions)] if args.decisions else []
        final, unresolved = build_consensus(args.task, rows, decisions)
    except (OSError, LoadError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in final), encoding="utf-8")
    log = adjudication_log(args.task, final, unresolved)
    if args.log:
        args.log.write_text(log, encoding="utf-8")
    print(log)
    print(f"wrote {args.out}")
    return 1 if unresolved else 0


def _quiz(args: argparse.Namespace) -> int:
    from annoqa.quiz import GUIDELINES, PASS_MARK, ask, grade, questions_for, save_result

    if args.task not in GUIDELINES:
        print(f"error: unknown task {args.task!r}; choose from {', '.join(GUIDELINES)}", file=sys.stderr)
        return 2
    if not args.annotator.strip() or args.annotator == "ref":
        print("error: pick your own annotator id (not empty, not 'ref')", file=sys.stderr)
        return 2
    if args.answers:
        try:
            answers = [int(x) - 1 for x in args.answers.split(",")]
        except ValueError:
            print("error: --answers takes numbers separated by commas, e.g. 2,1,3,2", file=sys.stderr)
            return 2
    else:
        print(f"Quiz on {GUIDELINES[args.task]}: {len(questions_for(args.task))} questions, pass mark {PASS_MARK:.0%}.")
        answers = ask(args.task)
    result = grade(args.task, answers)
    print(f"\nScore: {result['score']}/{result['total']}: {'pass' if result['passed'] else 'not passed'}")
    for m in result["missed"]:
        print(f'- {m["id"]}: the answer is "{m["correct"]}". {m["explain"]} See {m["section"]}.')
    print(f"saved {save_result(args.dir, args.annotator, result)}")
    return 0 if result["passed"] else 1


def _datacards(args: argparse.Namespace) -> int:
    from annoqa.datacards import build_datacards, datacards_path

    text, path = build_datacards(), datacards_path()
    if args.check:
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            print(f"error: {path} is out of date; run `annoqa datacards`", file=sys.stderr)
            return 1
        print(f"{path} is up to date")
        return 0
    path.write_text(text, encoding="utf-8")
    print(f"wrote {path}")
    return 0


def _workbench(args: argparse.Namespace) -> int:
    from annoqa.practice import TASKS
    from annoqa.workbench import write_workbench

    if not args.annotator.strip() or args.annotator == "ref":
        print("error: pick your own annotator id (not empty, not 'ref')", file=sys.stderr)
        return 2
    tasks = args.task or list(TASKS)
    unknown = [t for t in tasks if t not in TASKS]
    if unknown:
        print(f"error: unknown task(s) {', '.join(unknown)}; choose from {', '.join(TASKS)}", file=sys.stderr)
        return 2
    for path in write_workbench(args.dir, args.annotator, tasks):
        print(f"wrote {path}")
    print(f"open a page in your browser, label, then Export JSONL into {args.dir}/ and run annoqa score")
    return 0


def _practice(args: argparse.Namespace) -> int:
    from annoqa.practice import TASKS, write_blanks, write_results

    if not args.annotator.strip() or args.annotator == "ref":
        print("error: pick your own annotator id (not empty, not 'ref')", file=sys.stderr)
        return 2
    if args.command == "blank":
        tasks = args.task or list(TASKS)
        unknown = [t for t in tasks if t not in TASKS]
        if unknown:
            print(f"error: unknown task(s) {', '.join(unknown)}; choose from {', '.join(TASKS)}", file=sys.stderr)
            return 2
        try:
            for path in write_blanks(args.dir, args.annotator, tasks, force=args.force):
                print(f"wrote {path}")
        except FileExistsError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(f"next: read {args.dir / 'HOW-TO-LABEL.md'}")
        return 0
    try:
        scores, target = write_results(args.dir, args.annotator, args.out)
    except (OSError, LoadError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for s in scores:
        agreement = f"{s.agree}/{s.compared} agree with reference" if s.compared else "nothing compared yet"
        print(
            f"{s.title}: {s.done}/{s.total} labelled, {s.errors} format error(s), "
            f"{s.mismatches} mechanical contradiction(s), {agreement}"
        )
    print(f"wrote {target}")
    return 0


def _code_check(args: argparse.Namespace) -> int:
    from annoqa.codeeval import build_code_report, check, load_code_items, load_code_labels

    try:
        items = load_code_items(args.items)
        labels = [lb for path in args.labels for lb in load_code_labels(path)]
    except (OSError, LoadError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    findings = check(labels, items)
    for f in findings:
        print(f"{f.kind}: {f.where}: {f.code} [{f.annotator} / {f.item_id}] {f.message}")
    report = build_code_report(labels, items, gold=args.gold)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
        print(f"wrote {args.out}")
    n_err = sum(f.kind == "error" for f in findings)
    print(f"{len(labels)} label(s): {n_err} error(s), {sum(f.kind == 'mismatch' for f in findings)} mismatch(es)")
    return 1 if n_err else 0


def _fact_check(args: argparse.Namespace) -> int:
    from annoqa.factuality import build_fact_report, check, load_fact_items, load_fact_labels

    try:
        items = load_fact_items(args.items)
        labels = [lb for path in args.labels for lb in load_fact_labels(path)]
    except (OSError, LoadError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    findings = check(labels, items)
    for f in findings:
        print(f"{f.kind}: {f.where}: {f.code} [{f.annotator} / {f.item_id}] {f.message}")
    if args.out:
        args.out.write_text(build_fact_report(labels, items, gold=args.gold), encoding="utf-8")
        print(f"wrote {args.out}")
    n_err = sum(f.kind == "error" for f in findings)
    print(f"{len(labels)} label(s): {n_err} error(s), {len(findings) - n_err} warning(s)")
    return 1 if n_err else 0


def _traj(args: argparse.Namespace) -> int:
    from annoqa.trajeval import (
        build_traj_report,
        check,
        load_hidden,
        load_traj_labels,
        load_trajectories,
        render_packet,
    )

    try:
        trajs = load_trajectories(args.items)
        if args.command == "traj-show":
            packet = render_packet(trajs)
            if args.out:
                args.out.write_text(packet, encoding="utf-8")
                print(f"wrote {args.out}")
            else:
                print(packet)
            return 0
        hidden = load_hidden(args.hidden)
        labels = [lb for path in args.labels for lb in load_traj_labels(path)]
    except (OSError, LoadError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    findings = check(labels, trajs, hidden)
    for f in findings:
        print(f"{f.kind}: {f.where}: {f.code} [{f.annotator} / {f.trajectory_id}] {f.message}")
    if args.out:
        args.out.write_text(build_traj_report(labels, trajs, hidden, gold=args.gold), encoding="utf-8")
        print(f"wrote {args.out}")
    n_err = sum(f.kind == "error" for f in findings)
    print(f"{len(labels)} label(s): {n_err} error(s), {sum(f.kind == 'mismatch' for f in findings)} mismatch(es)")
    return 1 if n_err else 0


def _rubric(args: argparse.Namespace) -> int:
    from annoqa.rubrics import build_rubric_report, lint, load_grades, load_rubric_tasks, load_rubrics

    try:
        tasks = load_rubric_tasks(args.tasks)
        rubrics = load_rubrics(args.rubrics)
        grades = [g for path in args.grades for g in load_grades(path)]
    except (OSError, LoadError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    findings = [f for rb in rubrics for f in lint(rb)]
    for f in findings:
        print(f"{f.kind}: {f.task_id} {f.version} {f.criterion}: {f.code} {f.message}")
    if args.out:
        args.out.write_text(build_rubric_report(tasks, rubrics, grades, reference=args.reference), encoding="utf-8")
        print(f"wrote {args.out}")
    n_err = sum(f.kind == "error" for f in findings)
    print(f"{len(rubrics)} rubric(s): {n_err} lint error(s), {len(findings) - n_err} warning(s)")
    return 1 if n_err else 0


def _steps(args: argparse.Namespace) -> int:
    from annoqa.process import (
        build_step_report,
        check,
        load_solutions,
        load_step_hidden,
        load_step_labels,
        render_solutions,
    )

    try:
        sols = load_solutions(args.items)
        if args.command == "step-show":
            text = render_solutions(sols)
            if args.out:
                args.out.write_text(text, encoding="utf-8")
                print(f"wrote {args.out}")
            else:
                print(text)
            return 0
        hidden = load_step_hidden(args.hidden)
        labels = [lb for path in args.labels for lb in load_step_labels(path)]
    except (OSError, LoadError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    findings = check(labels, sols, hidden)
    for f in findings:
        print(f"{f.kind}: {f.where}: {f.code} [{f.annotator} / {f.solution_id}] {f.message}")
    if args.out:
        args.out.write_text(build_step_report(labels, sols, hidden), encoding="utf-8")
        print(f"wrote {args.out}")
    n_err = sum(f.kind == "error" for f in findings)
    print(f"{len(labels)} label(s): {n_err} error(s), {sum(f.kind == 'mismatch' for f in findings)} mismatch(es)")
    return 1 if n_err else 0


def _judge(args: argparse.Namespace) -> int:
    from annoqa.judgeaudit import (
        audit,
        build_judge_report,
        command_judge,
        gold_from_labels,
        load_run,
        make_probes,
        reference_judges,
        run_judge,
        save_run,
    )

    try:
        items = load_items(args.items)
        gold = gold_from_labels(load_labels(args.gold), args.gold_annotator)
    except (OSError, LoadError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not gold:
        print(f"error: no labels from annotator {args.gold_annotator!r}", file=sys.stderr)
        return 2
    refs = reference_judges(gold)
    probes = make_probes(items, gold)
    results = []
    for spec in args.judge:
        if spec.startswith("cmd:"):
            judge, name = command_judge(spec[4:]), spec[4:]
        elif spec in refs:
            judge, name = refs[spec], spec
        else:
            print(
                f"error: unknown judge {spec!r} (reference judges: {', '.join(refs)}; or cmd:<command>)",
                file=sys.stderr,
            )
            return 2
        try:
            raw = run_judge(judge, probes)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
            print(f"error: judge {name!r} failed: {exc}", file=sys.stderr)
            return 2
        if args.record:
            args.record.mkdir(parents=True, exist_ok=True)
            save_run(args.record / (re.sub(r"[^A-Za-z0-9_.-]+", "_", name) + ".jsonl"), name, raw)
        results.append(audit(name, raw, gold))
    for path in args.run:
        name, raw = load_run(path)
        results.append(audit(name, raw, gold))
    report = build_judge_report(results, items, gold)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
