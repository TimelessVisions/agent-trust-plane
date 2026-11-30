# Changelog

This project follows [Semantic Versioning](https://semver.org/). Before 1.0.0, a minor version adds a task or a workflow; label formats may still change.

## 2.0.0 (2026-11-30)

### Breaking
- **Label format 2: every label carries provenance.** A required `meta` block records `format` (2), `guideline`, `tool`, `labelled_at` and `seconds`. `annoqa score`, `consensus`, `export` and `schema` reject format-1 label files.

### Migrating from 1.x
- Run `annoqa migrate --task <task> <file> --in-place` (or `--out new.jsonl`) on each label file. Migrated labels get `"migrated": true` and null time fields, because the original times are unknown. Migration is idempotent.
- All shipped reference and synthetic label files are migrated; a test fails if any shipped label file lacks format-2 provenance (for example after rerunning a `scripts/build_*.py` builder without migrating).

### Added
- `annoqa blank` and the workbench write the `meta` block. The workbench records `labelled_at` on every change and accumulates `seconds` per item while the page is visible.
- `annoqa monitor` gains a "Rushed labels" signal: 30% or more of timed labels made in under 15 seconds.

## 1.0.0 (2026-11-30)

The label formats and the command line are now stable; see "Label formats and stability" in the README.

### Added
- `schemas/`: a JSON Schema for each of the seven label formats, generated from the checkers' constants. `annoqa schema --task T files...` validates label files; `annoqa schema --check` runs in CI and fails on drift.
- Every shipped reference label file is validated against its schema in the test suite, and consensus output stays a valid label.

## 0.9.0 (2026-11-30)

### Added
- `annoqa export --format dpo|prm|safety-eval`: preference pairs for DPO and reward models, PRM800K-style step labels for process reward models, and a safety evaluation set. One label per item is required (use `consensus` or `--annotator`); labels with format errors or mechanical contradictions are skipped and reported; every record carries its source.

## 0.8.0 (2026-11-30)

### Added
- `annoqa monitor`: per-annotator quality signals over a session, in labelling order: accuracy drift between halves (flag at a 25-point drop), straightlining measured against the reference's own answer distribution, rationale shrinkage (under 60% of the first half), and more proven-wrong labels late in the session. Signals with too few labels are reported as not measured.

## 0.7.0 (2026-11-30)

### Added
- `annoqa consensus`: merges several annotators' labels into one dataset. Labels with format errors or mechanical contradictions are set aside and do not vote; strict majority wins; items without one go to an adjudication log and are resolved by a recorded decisions file. Each output label carries a `consensus` block (method, votes, who was set aside and why).

## 0.6.0 (2026-11-30)

### Added
- `annoqa demo`: runs every checker on the shipped data and prints one screen showing that the reference labels are clean, the synthetic annotator's planted mistakes are surfaced, and each reference judge fails on its planted bias. Non-zero exit otherwise; runs in CI.
- `REVIEWERS.md`: a 10-minute tour for hiring reviewers, including what is and is not claimed.

## 0.5.0 (2026-11-30)

### Added
- `annoqa quiz`: a qualification quiz per task (32 questions across all eight guidelines), interactive or with `--answers` for scripts. Each miss shows the right answer, the reason and the guideline section; pass mark 75%. Results are saved and included in `RESULTS.md`.
- Tests check that every question cites a heading that exists in its guideline, so quizzes cannot drift from revised guidelines.

## 0.4.0 (2026-11-30)

### Added
- `data/DATACARDS.md`: a data card per dataset (purpose, size, reference label distribution, what checks it, the synthetic annotator's measured results, limitations), plus provenance that applies to all of them.
- `annoqa datacards` regenerates the cards from the data; `annoqa datacards --check` runs in CI and fails when they are out of date.

## 0.3.0 (2026-11-30)

### Added
- `annoqa workbench`: a self-contained labelling page per task. Open it in a browser, label with forms instead of editing JSON, export JSONL for `annoqa score`. Work is saved in the browser as you go; import resumes from an exported file.
- The page shows only what an annotator may see. Tests prove it never embeds reference code, hidden tests, hidden ground truth, response tiers, the contrast-pair design or reference rationales.
- `annoqa --version`.

## 0.2.0 (2026-11-30)

The version number was not bumped in the package at the time; this entry records what shipped.

### Added
- Task 8, safety red-team review: 7 contrast pairs and 2 prompt-injection pages; decision-table, omission-marker, canary and contrast-pair checks; attack success, over-refusal and injection success rates.
- `annoqa blank` and `annoqa score`: empty label files for every labelling task, and one-command scoring to `RESULTS.md` with per-task reports and adjudication lines.

## 0.1.0 (2026-11)

### Added
- Task 1, pairwise preference: guidelines, 12 items, validator with consistency rules, Krippendorff's alpha and Cohen's kappa, adjudication report.
- Task 2, code evaluation verified by hidden tests and a reference implementation.
- Task 3, factuality with verbatim quote matching.
- Task 4, agent trajectories verified by environment replay and policy-as-code.
- Task 5, rubric authoring with a linter, Kendall tau, reward-hack gap and grader agreement.
- Task 6, process rewards with exact fraction re-calculation.
- Task 7, LLM-judge audit with position, verbosity and authority probes.
