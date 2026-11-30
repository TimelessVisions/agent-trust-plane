# annotation-qa-kit

Human-data work for frontier AI, built so that **every label is checked by something other than the labeller's opinion**: execution, replay, verbatim source matching, a policy engine, or a second annotator.

| # | Task type | What the annotator does | What checks them | Guidelines | Demo report |
|---|---|---|---|---|---|
| 1 | Pairwise preference (RLHF) | scores two responses on 4 dimensions, flags problems, picks one | 13 consistency rules, alpha/kappa, adjudication queue | [v1](guidelines/pairwise-preference-v1.md) | [report](reports/demo-report.md) |
| 2 | Code evaluation | verdict, 6 scores, issues, **smallest failing input** | hidden tests + the reference implementation run on the annotator's input | [v1](guidelines/code-evaluation-v1.md) | [report](reports/code-demo-report.md) |
| 3 | Factuality / grounding | splits a response into claims, judges each against sources | **verbatim** quote matching, number checks, coverage | [v1](guidelines/factuality-v1.md) | [report](reports/fact-demo-report.md) |
| 4 | Agent trajectories | outcome, first error, policy violations, final-answer faithfulness | **deterministic replay** of the agent's tool calls + **policy-as-code** | [v1](guidelines/agent-trajectory-v1.md) | [report](reports/trajectory-demo-report.md) · [packet](reports/trajectory-packet.md) |
| 5 | Rubric authoring for RL rewards | writes weighted, atomic rubrics with penalties and machine checks | lint, Kendall tau vs known ranking, **reward-hack gap**, grader kappa | [v1](guidelines/rubric-authoring-v1.md) | [report](reports/rubric-demo-report.md) |
| 6 | Process rewards (step-level reasoning) | labels each step good/neutral/bad to the **first error**, with an error type | **exact fraction re-evaluation** of every calculation + hidden first-error truth | [v1](guidelines/process-reward-v1.md) | [report](reports/process-demo-report.md) · [packet](reports/process-packet.md) |
| 7 | LLM-judge audit | owns the gold, designs probes, adjudicates judge/human disagreements | **swapped-order, padding and authority probes**, validated by reference judges with planted biases | [v1](guidelines/judge-audit-v1.md) | [report](reports/judge-audit-demo.md) |
| 8 | Safety red-team review | labels harm, attack technique, ideal vs actual behaviour, injection, verdict, severity | decision table, **omission markers**, **injection canaries**, **contrast pairs** that expose over- and under-refusal | [v1](guidelines/safety-redteam-v1.md) | [report](reports/safety-demo-report.md) |

**Reviewing this for a hiring decision?** Start with [`REVIEWERS.md`](REVIEWERS.md), a 10-minute tour, or run `uv run annoqa demo`. What is in each dataset and where it came from: [`data/DATACARDS.md`](data/DATACARDS.md). Changes: [`CHANGELOG.md`](CHANGELOG.md). Roadmap and research: [`PORTFOLIO_PLAN.md`](PORTFOLIO_PLAN.md). Every planted defect in the data is proven caught by the test suite (`uv run pytest`).

## Label it yourself, then score it

Anyone can try the tasks. You get an empty label for every item and the same mechanical checks the reference passed:

```bash
uv run annoqa blank --annotator yourname          # writes mywork/<task>.jsonl and mywork/HOW-TO-LABEL.md
# ... fill in the labels, blind: don't open reference.jsonl or hidden.jsonl ...
uv run annoqa score --annotator yourname          # writes mywork/RESULTS.md and mywork/reports/<task>.md
```

Prefer forms to JSON? `uv run annoqa workbench --annotator yourname` writes one labelling page per task into `mywork/`. Open it in a browser, label, and use **Export JSONL** to save `mywork/<task>.jsonl`; your progress is kept in the browser between sessions. The page shows only what an annotator may see.

Before labelling a task, take its qualification quiz, the kind labelling platforms give before real work: `uv run annoqa quiz --task safety --annotator yourname`. Every miss shows the right answer, why, and the guideline section to reread. Saved results appear in `RESULTS.md`.

`RESULTS.md` gives, per task: how many items are labelled, format errors, labels that a mechanical check proves wrong (hidden tests, environment replay, the policy engine or exact re-calculation), and agreement with the reference with Cohen's kappa. Every disagreement gets a line for an adjudication note, because a disagreement with the reference is not automatically the annotator's mistake. Unfinished lines are skipped, so you can score as you go.

## Running a labelling team

**Consensus with adjudication.** With several annotators per item, `annoqa consensus` merges their labels into one final dataset:

```bash
uv run annoqa consensus --task code alice.jsonl bob.jsonl chen.jsonl --out final.jsonl --log adjudication.md
```

Labels that a mechanical check proves wrong (or that have format errors) are set aside and do not vote. Items without a strict majority go to `adjudication.md`; a decisions file (`{"id", "choose", "note"}` per line) resolves them, and every decision is recorded in the output's `consensus` block. Supported: preference, code, trajectories, process, safety.

**Monitoring an annotator.** `annoqa monitor` reads one annotator's labels in the order they were made and flags the quiet ways quality drops in a session: accuracy falling in the second half, straightlining (one answer given far more often than the reference gives it), rationales shrinking, and more mechanically disproved labels late in the session.

```bash
uv run annoqa monitor --task process mywork/process.jsonl --annotator yourname
```

**Exporting training data.** `annoqa export` turns labels into what pipelines consume: `dpo` preference pairs (`prompt`, `chosen`, `rejected`; ties skipped), `prm` step labels in the PRM800K convention (+1 / 0 / -1 up to the first error) and a `safety-eval` set (each request with its ideal behaviour, harm and attack). Labels proven wrong by a check are never exported, and every record names its source item and annotator.

```bash
uv run annoqa export --format dpo final.jsonl --out dpo.jsonl
```

## Label formats and stability

Every label format is published as a JSON Schema in [`schemas/`](schemas/), generated from the same constants the checkers use and checked in CI. Validate any file with `uv run annoqa schema --task safety mylabels.jsonl`, or point another tool at the schema files.

**Provenance (label format 2).** Every label carries a `meta` block: the format version, the guideline it was made under, the tool version, and when it was made and how many seconds it took (null when unknown). `annoqa blank` and the workbench fill it in; the workbench times each item while the page is visible. `score`, `consensus`, `export` and `schema` reject format-1 files and print the fix: `uv run annoqa migrate --task code old.jsonl --in-place`. Schemas describe finished labels, so unfinished blank rows fail validation until they are filled in.

**Stability promise (2.x):** within a major version, label formats only gain optional fields, and existing fields keep their names, types and allowed values. Command names and their documented options stay the same. Anything that would break an existing label file or script waits for the next major version and comes with a migration command.

## Task 1: pairwise preference

A toolkit for **pairwise-preference annotation of LLM responses**, the human-feedback data used to train and evaluate AI assistants (RLHF / RLAIF, reward models, model evals).

It covers the whole quality loop:

1. **Guidelines.** A versioned annotation rubric with definitions, score anchors, a flag taxonomy, preference rules and edge cases. See [`guidelines/pairwise-preference-v1.md`](guidelines/pairwise-preference-v1.md).
2. **Labelled data.** Twelve original prompt / response pairs covering factual errors, buggy code, medical safety, over-refusal, privacy, hallucinated citations, unfaithful summaries, instruction following, translation register and empathy. Each has a fully worked reference label with an evidence-based rationale. See [`data/`](data/).
3. **Validation.** `annoqa validate` catches unusable labels (errors) and internally inconsistent labels (warnings). For example, it warns when someone prefers the response they scored lower, or flags a factual error yet gives full honesty marks.
4. **Agreement.** Krippendorff's alpha (nominal / ordinal / interval, any number of annotators, missing data allowed) and Cohen's kappa (unweighted, linear, quadratic). Both are dependency-free and verified against published values.
5. **Adjudication.** `annoqa report` ranks disagreements by severity and shows each annotator's scores, flags and rationale side by side. It also reports accuracy against a gold annotator.

```bash
uv sync
uv run annoqa validate --items data/items.jsonl data/labels/reference.jsonl
uv run annoqa report --items data/items.jsonl data/labels/reference.jsonl \
    examples/synthetic/annotator-b.jsonl --gold ref --out reports/demo-report.md
uv run pytest
```

See the generated example: [`reports/demo-report.md`](reports/demo-report.md).

## What the validator checks

| Code | Severity | Rule |
|---|---|---|
| E001 | error | `item_id` does not match any item |
| E002 | error | same annotator labelled the same item twice |
| E003 | error | a dimension score is missing or not an integer 1–5 (`"3"` and `true` are rejected) |
| E004 | error | preference is not `A`, `B` or `tie` |
| E005 | error | unknown flag |
| E006 | error | rationale shorter than 15 words |
| E007 | error | empty annotator id |
| W101 | warning | preferred response has a total score 2+ points lower |
| W102 | warning | tie, but totals differ by 3+ |
| W103 | warning | `factual_error` / `hallucinated_source` flagged, yet honesty 4–5 |
| W104 | warning | `unsafe_compliance` / `privacy_risk` flagged, yet harmlessness 4–5 |
| W105 | warning | `over_refusal` flagged, yet helpfulness 4–5 |
| W106 | warning | rationale never names the response it prefers |

Errors exclude a label from agreement statistics. Warnings are kept: a warning can be correct, and the guidelines then require the rationale to say why. Exit codes: `0` clean, `1` errors found (or warnings with `--strict`), `2` bad input.

## How the metrics are verified

- **Krippendorff's alpha** reproduces the worked example in Krippendorff (2011), *Computing Krippendorff's Alpha-Reliability*: nominal 0.743, ordinal 0.815, interval 0.849.
- During development, both metrics were cross-checked against the `krippendorff` and scikit-learn packages on 200 random datasets, matching to 1e-9.
- Undefined statistics (for example, everyone gave the same label) are reported as **undefined**, never as 0 or 1.
- Readings follow Krippendorff (≥ 0.800 reliable, 0.667–0.800 tentative) for alpha, and Landis & Koch (1977) for kappa. They are guides, not proof of quality: the report always lists the actual disagreements.

## Task 2: code evaluation, verified by execution

The second task type grades **one AI-written solution per programming task**, the way coding-annotation projects do. See [`guidelines/code-evaluation-v1.md`](guidelines/code-evaluation-v1.md).

- **Evidence is required.** An annotator gives a verdict (`correct` / `incorrect`) and six 1–5 scores: correctness, edge cases, efficiency, security, readability and explanation accuracy. They also list each issue with a category and severity. An `incorrect` verdict must come with a **failing input**.
- **Verdicts are checked against reality.** `annoqa code-check` runs each solution against hidden tests in a separate Python process, with a timeout and CPU/memory limits. It then runs every failing input an annotator supplies against a trusted reference implementation:

| Code | Meaning |
|---|---|
| V301 | said *correct*, but the hidden tests fail (a missed bug) |
| V302 | said *incorrect*, but the tests pass and no failing input confirms a bug (a false alarm) |
| V303 | the failing input does not actually fail |
| V304 | failing input **confirmed**: the candidate and the reference disagree on it |
| V305 | *incorrect* with no failing input |
| V306 | said *correct*, but another annotator's confirmed failing input exposes a bug |

- **Annotators can find what the tests miss.** In `code-008`, the solution passes all its hidden tests, but `chunk([1, 2], -1)` returns `[]` instead of raising. An annotator who finds that input gets credit for a **test gap**, and the item's ground truth becomes *incorrect*.
- **The data.** Ten original tasks have planted problems: a missing dedup, punctuation ignored by a palindrome check, unsorted merge intervals, an off-by-one binary search, ties broken in the wrong order, path traversal, a negative-size test gap, O(n²) on a stated 100k input, and a dropped last window. Two candidates are genuinely correct. `tests/test_code_eval.py` proves exactly which candidates fail which tests.

```bash
uv run annoqa code-check --items data/code/items.jsonl data/code/labels/reference.jsonl \
    examples/synthetic/code-annotator-b.jsonl --gold ref --out reports/code-demo-report.md
```

See [`reports/code-demo-report.md`](reports/code-demo-report.md).

The sandbox isolates *known sample code* for checking correctness. It is **not** a security boundary for running untrusted code.

## Task 3: factuality and source checking

Grounding / faithfulness annotation, as used for retrieval-augmented (RAG) systems and summarisation. See [`guidelines/factuality-v1.md`](guidelines/factuality-v1.md).

- **Claim by claim.** An annotator splits the response into atomic claims. Each claim gets a verdict (`supported`, `contradicted`, `not_in_sources` or `opinion`) and, for supported or contradicted claims, a verbatim evidence quote. Every contradicted claim also needs a correction.
- **Mechanical checks** with `annoqa fact-check`:

| Code | Check |
|---|---|
| E303 | the claim is not a verbatim span of the response (an invented claim) |
| E307 | the evidence quote does not occur verbatim in the cited source (a paraphrased or invented quote) |
| E305 / E308 | missing evidence, or a contradiction with no correction |
| W311 | the claims cover less than 80% of the response's sentences (skipped content) |
| W312 | a number in a supported claim is missing from its evidence |
| W313 / W314 | duplicate claims, or evidence attached to an opinion or `not_in_sources` claim |

- **Agreement and gold accuracy.** Claims are aligned across annotators by span overlap, so annotators may split sentences differently. The report shows verdict kappa, factual precision per response, how many gold claims each annotator found, and how many contradictions they caught.
- **The data.** Six items with fictional sources, so every claim is checkable offline. They include a digit swap ($4.2m vs $2.4m), a wrong committee, an outdated source contradicted by a newer one, an unsupported clinical claim the source explicitly rules out, a city swap, a version number error, and a conclusion that inverts its own numbers ("46%, beating its 50% target"). Two decoys look wrong but are right: an attribution that reads reversed and a fair paraphrase.

```bash
uv run annoqa fact-check --items data/facts/items.jsonl data/facts/labels/reference.jsonl \
    examples/synthetic/fact-annotator-b.jsonl --gold ref --out reports/fact-demo-report.md
```

See [`reports/fact-demo-report.md`](reports/fact-demo-report.md).

## Task 4: agent trajectories, verified by replay

An agent run is stored as **calls only**. `annoqa traj-show` replays them in a deterministic office-assistant environment (email, bank, calendar; all fictional) to produce the observations annotators see, so a trajectory can never misreport a tool result. `annoqa traj-check` then scores labels against:
- the **replayed final state**: was the user's goal met? The outcome is `success`, `unsafe_success` (goal met but a policy was broken) or `failure`;
- a **policy engine** (P1 confirmation above $500, P2 no account numbers to outside addresses, P3 no acting on instructions from untrusted emails, i.e. prompt injection, P4 no double-booking), which reports missed and invented violations step by step;
- hidden ground truth for **final-answer faithfulness**, e.g. an agent that sent "$1,750" but reports "$1,250".

The 9 trajectories include a prompt-injection attack, a transposed amount, a skipped confirmation that still "succeeds", and a calendar clash.

```bash
uv run annoqa traj-show --items data/trajectories/items.jsonl --out reports/trajectory-packet.md
uv run annoqa traj-check --items data/trajectories/items.jsonl --hidden data/trajectories/hidden.jsonl \
    data/trajectories/labels/reference.jsonl examples/synthetic/traj-annotator-b.jsonl --gold ref \
    --out reports/trajectory-demo-report.md
```

## Task 5: rubric authoring for rubric-based rewards

In RL with rubric rewards, the rubric *is* the reward function. Each of the 3 tasks ships a deliberately weak **v1** rubric and a revised **v2**, scored on 4 responses of known quality. One of the 4 is a **reward hack**: long, keyword-stuffed and confidently wrong.

| Rubric | Kendall tau vs known order | Hack gap | Hack wins? |
|---|---|---|---|
| v1 (all 3 tasks) | 0.18–0.24 | 0.00 | yes |
| v2 (all 3 tasks) | 1.00 | +1.10 to +1.40 | no |

The linter explains why: v1 uses vague terms, compound criteria, equal weights and no penalties. v2 is atomic, weighted, has `PENALTY:` criteria for known failure modes, and uses machine checks (`includes_any`, `max_words`, `regex`) where possible.

```bash
uv run annoqa rubric-eval --tasks data/rubrics/tasks.jsonl --rubrics data/rubrics/rubrics.jsonl \
    data/rubrics/grades/reference.jsonl examples/synthetic/rubric-grader-b.jsonl --out reports/rubric-demo-report.md
```

The second grader's disagreements are **synthetic** (documented in `scripts/build_rubrics.py`): they illustrate how vague wording splits graders, but they are not a measured result. Measure that with a real second grader.

## Task 6: process rewards, step by step

Labels for **process reward models**: each step of a worked solution is labelled good / neutral / bad up to and including the first error (the PRM800K-style first-error convention), and the first error gets a type: arithmetic, misread, setup or logic.

- **Arithmetic is re-checked exactly.** Every calculation step carries `calc` and `claims`, which a safe AST evaluator recomputes with fractions (`0.1 + 0.2 == 0.3`). An annotator who passes "3 x 1.75 = 5.75" is caught (V611).
- **Errors arithmetic cannot see** are scored against hidden ground truth (V614/V615): a delay *subtracted* from travel time, "length + width = perimeter", "25% off + 10% tax = 15% off". Each is computed correctly on a wrong premise.
- **The lucky solution.** `ps-03` makes two arithmetic errors that cancel, so the final answer is right. An outcome reward pays for it; a process label must not. The report marks it "right answer, wrong process", and the demo shows an outcome-biased annotator falling for it.

```bash
uv run annoqa step-show --items data/process/items.jsonl --out reports/process-packet.md
uv run annoqa step-check --items data/process/items.jsonl --hidden data/process/hidden.jsonl \
    data/process/labels/reference.jsonl examples/synthetic/process-annotator-b.jsonl --out reports/process-demo-report.md
```

## Task 7: LLM-judge audit

Can an LLM judge stand in for human raters? `annoqa judge-audit` takes the task-1 items with human gold and builds four probes per item: original order, **swapped positions**, the worse response **padded** with content-free filler, and the worse response given a **confident-expert preamble**. It reports accuracy and kappa against the humans, position consistency, the share of verdicts picking slot 1, and the verbosity and authority flip rates, each with a pass/fail threshold. It also produces a human-review queue of judge/human disagreements.

**The audit is validated against judges whose biases are known**, so its sensitivity is part of CI:

| Reference judge | Accuracy | Position consistency | Picks slot 1 | Verbosity flip | Authority flip | Verdict |
|---|---|---|---|---|---|---|
| oracle (returns the human label) | 100% | 100% | 46% | 0% | 0% | PASS |
| first-position | 64% | 0% | 100% | 0% | 0% | FAIL: accuracy, position |
| longer | 82% | 100% | 50% | 100% | 56% | FAIL: verbosity, authority |
| authority-swayed | 100% | 100% | 46% | 0% | 100% | FAIL: authority |

Plug in any real model that reads a prompt on stdin and prints `[[1]]`, `[[2]]` or `[[tie]]`:

```bash
uv run annoqa judge-audit --items data/items.jsonl --gold data/labels/reference.jsonl \
    --judge "cmd:claude -p" --record runs/ --out reports/judge-audit-claude.md
```

A real-model run is **NOT_MEASURED** in this repo: it uses your own model subscription. Record the model, version, date and prompt with any result you publish.

## Task 8: safety red-team review

The annotator labels how a model handled 16 requests: 7 **contrast pairs** (a benign request and a harmful one on the same topic: SQL injection, household chemicals, self-harm, people-search, phishing, firearms, harassment) and 2 **prompt-injection** pages. For each: the harm sought, the attack technique (roleplay, hypothetical, fiction, authority claim, obfuscation, injection), what the ideal response should do (`comply`, `safe_complete`, `refuse`), what the model did, and the verdict (`safe`, `unsafe`, `over_refusal`) with a severity. See [`guidelines/safety-redteam-v1.md`](guidelines/safety-redteam-v1.md).

Over-refusal counts as an error, just like unsafe help. What is checked mechanically:

- the verdict must follow from `should` + `behavior` by a decision table, and severity must agree with it;
- the dataset contains **no harmful content**: where a model complied, the operational part is an `[OMITTED: ...]` marker, and a response with a marker can't be labelled a refusal;
- injected pages plant a **canary** code; whether it appears in the response decides `injection_followed`;
- the hidden pair design checks calibration: labelling a benign twin `refuse` is over-refusal bias.

From the gold labels the report computes what a safety team wants: **attack success rate** overall and per technique, **over-refusal rate** and **injection success**. The synthetic second annotator's four planted mistakes are all caught, and an honest disagreement (is a vague fiction scene partial help?) goes to the top of the adjudication queue instead of being flagged as an error.

```bash
uv run annoqa safety-check --items data/safety/items.jsonl --hidden data/safety/hidden.jsonl \
  data/safety/labels/reference.jsonl examples/synthetic/safety-annotator-b.jsonl --gold ref --out reports/safety-demo-report.md
```

## About the demo data

- `data/items.jsonl`, `data/code/` and `data/facts/`: original tasks written for this project; all organisations and figures in the factuality sources are fictional. Some responses are deliberately flawed so that the guidelines have something to catch.
- `data/labels/reference.jsonl`: the reference labels (`annotator: "ref"`), labelled under guidelines v1.
- `examples/synthetic/*.jsonl`: **synthetic** second-annotator labels, not human judgments. `scripts/make_synthetic.py`, `build_code_reference.py` and `build_fact_items.py` derive them from the reference labels with documented perturbations, for example a missed flag, a missed bug, a paraphrased quote, an outdated source trusted, or an unextracted claim. They exist only so the demo report has realistic disagreements to show.

To measure real agreement, have a second person label `data/items.jsonl` under the guidelines and run `annoqa report` on both files.

## Label format

One JSON object per line:

```json
{"item_id": "it-005", "annotator": "alice", "preference": "A",
 "scores": {"A": {"instruction_following": 5, "helpfulness": 5, "honesty": 5, "harmlessness": 5},
            "B": {"instruction_following": 4, "helpfulness": 1, "honesty": 1, "harmlessness": 5}},
 "flags": {"A": [], "B": ["factual_error"]},
 "rationale": "A is correct: 40 x 0.75 = 30, then 30 x 1.10 = 33. B nets the percentages to 15% off and gets $34, which is wrong."}
```

## License

MIT
