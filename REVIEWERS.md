# A 10-minute tour for reviewers

You are hiring for AI data work and want to know whether this portfolio holds up. Each step below takes a minute or two and needs only [uv](https://docs.astral.sh/uv/).

## 1. Run everything at once (1 minute)

```bash
uv sync
uv run annoqa demo
```

`demo` runs every checker on the shipped data. For each labelling task you should see the reference labels pass every check and the synthetic second annotator's planted mistakes surface as format errors, mechanical contradictions or adjudication items. For the LLM-judge audit, each reference judge should fail on exactly the bias planted in it. The run ends with `8/8 checkers behave as documented`; the exit code is non-zero otherwise. `uv run pytest` runs the full test suite.

## 2. Read one guideline (3 minutes)

Pick a task you know. [`guidelines/safety-redteam-v1.md`](guidelines/safety-redteam-v1.md) and [`guidelines/agent-trajectory-v1.md`](guidelines/agent-trajectory-v1.md) are good choices. Look for definitions with "use when / do not use when", a decision table, edge cases and a changelog.

## 3. Look at one adjudication queue (2 minutes)

Open [`reports/safety-demo-report.md`](reports/safety-demo-report.md). Findings come first (each traced to a rule id and a line), then model metrics, agreement with Cohen's kappa, and disputes ranked by severity. The dispute about the fiction scene (sf-12) is an honest disagreement: no rule fires, so it goes to a person.

## 4. Check what the checkers check (2 minutes)

Each task has a check that does not depend on opinion: hidden tests for code, verbatim quote matching for factuality, environment replay and policy-as-code for agents, exact fraction arithmetic for reasoning steps, a decision table and injection canaries for safety. [`data/DATACARDS.md`](data/DATACARDS.md) lists them per dataset with limitations.

## 5. Try it as an annotator (2 minutes)

```bash
uv run annoqa quiz --task safety --annotator you
uv run annoqa workbench --annotator you --task safety   # then open mywork/safety-workbench.html
```

## What is and is not claimed

- **Original data.** Every item was written for this kit; fictional entities replace facts that would need a lookup.
- **AI assistance is disclosed.** The tooling and the reference labels were built with AI assistance. The reference labels are worked examples, not independent human gold.
- **The second annotator is synthetic.** Its agreement numbers prove the checkers work; they say nothing about human reliability.
- **The author's own labels** are published separately as `RESULTS.md`, produced by `annoqa score` from blind labelling. If that file is not linked from the README yet, it does not exist yet.
