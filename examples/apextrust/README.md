# ApexTrust · One limit across three tools

## Gateway and MCP integration

From the repository root with Python 3.12 and uv, run

```sh
uv run python examples/apextrust/integration.py
uv run python -m pytest tests/compat/test_apextrust_sandbox.py
```

Alternatively install agent-trust-plane==0.4.0 and mcp==2.4.1 in an isolated Python environment and run the scripts with that interpreter. The repository's existing CI runs the compat test through pytest. It checks the reference benchmark, provider and gateway unit tests, and both MCP runs.

Three separately authenticated agents share a signed delegation budget scoped to order 0418. The reference ledger checks each proposal alongside ATP. A tool runs only when both allow and ATP releases the execution grant. A gateway denial is final for this run. There is no approval override in the integrated path.

| Proposed value | ATP | Normal reply | Simulated lost reply |
|---|---|---|---|
| $200 refund | ALLOW | Receipt 1 | Receipt 1 recovered by lookup |
| $200 credit | ALLOW | Receipt 2 | Receipt 2 recovered by lookup |
| $200 replacement | DENY | No intent | No intent |

The second run intentionally logs two MCP tool failures on stderr. These simulate lost acknowledgments after commit. The client reads provider state using the same operation key and verifies the returned amount, tool, key, status and receipt before reporting success to ATP. It never automatically resends a write. Both runs inspect the sandbox database and must finish with two receipts worth $400 and no third intent. Output JSON includes the decision trace IDs. The gateway checks trace integrity before teardown.

## Reference ledger

A local experiment in checking compensation across agents. A refund, store credit and replacement share a single case budget. The simulator prices each at face value in USD cents. Each action posts immediately to SQLite or stays pending for a manager. An approval applies once to the stored request and can exceed the cap. It expires after 300 simulated seconds or becomes stale if another action changes the committed balance.

## Offline reference walkthrough

From the repository root, run these commands. No additional packages or credentials are needed.

```sh
cd examples/apextrust
python verify.py
python replay.py
```

Open the generated ApexTrust.html in a browser. With a $500 cap, the third $200 action waits for review. Approve it and export the test. Copy the JSON into this directory, then run `python replay.py case-0418.json`. A changed trace fails with a nonzero exit code. Reset and move the limit to $600 to see the same sequence complete automatically. The HTML replays precomputed results, including the two manager choices.

## What the benchmark measures

Six permutations of three tools × five prior balances ($100, $200, $300, $400, $450) × five final offsets from the $500 cap (−100, −1, 0, +1, +100 cents). Two equal actions build each prior balance. Every individual amount is under $500 by construction.

| Decision on final action | Per-action cap alone | Shared case ledger |
|---|---:|---:|
| Over limit, allowed in error | 60/60 | 0/60 |
| Within limit, held in error | 0/90 | 0/90 |

This deliberately isolates aggregation. The baseline is a simple arithmetic predicate. A competitor with shared state might match the ledger exactly. These are synthetic test results, with no estimate of incident frequency or prevented loss. Local p95 covers 450 submit calls, including SQLite connect and commit, excluding network and provider time.

Ten separate races each issue two $300 requests through independent connections. Exactly one should post. Additional checks cover duplicate keys, changed payloads, customer and tenant isolation, invalid amounts, rejected, expired, unauthorized, stale and reused approvals.

## Boundaries

The HTML approval example and 150 synthetic sequences exercise the separate reference model. The gateway test covers one fixed order in two modes. Identity, valuation and case mapping are fixtures. Each run has a fresh in-memory ATP gateway and temporary databases. The provider stores durable simulated receipts and implements idempotency for one order in SQLite. It is a local test double without its own authorization. Never connect it to real money.

The test simulates a lost confirmation as a tool error. A transport disconnect, a restart across MCP transport or two independent live providers require separate validation. Next, use a read-only replay of merchant-approved anonymized cases to compare actual provider receipts with intended compensation and quantify false holds.

## Restart and revocation drill

Run `uv run python examples/apextrust/recovery.py` from the repository root.
The compatibility suite runs this drill and its negative tests automatically.
The worker uses the ATP SQLite runtime and the direct local Commerce adapter.
Each row below uses a fresh $500 signed order delegation. The worker exits
abruptly with code 42. A new gateway opens the same database, verifies the
trace, and looks up the fixed $200 refund. A second reopen repeats the lookup.

| Worker exit | Provider writes | First recovery | Second recovery | Completed events |
|---|---:|---|---|---:|
| After release, before dispatch | 0 | HELD | HELD | 0 |
| After intent, before commit | 0 | HELD | HELD | 0 |
| After provider commit, before acknowledgement | 1 | CONFIRMED | ALREADY_CONFIRMED | 1 |

Each branch checks a different agent's $300.01 request is denied and a $300
request is authorized. Revoking the root before execution must then prevent
release of that $300 grant. The operator lookup path has no dispatch callback.
Missing evidence leaves the reservation open for manual investigation. A
malformed posted receipt stops recovery. The harness never frees an uncertain
reservation on a timer.

This is an isolated experiment. A trusted local operator controls the keys,
provider and databases. All state is temporary. Recovery assumes one order,
one refund trace and one sequential operator. It does not authenticate a remote
provider, deliver background recovery, coordinate multiple recovery workers,
or prove exactly-once execution for arbitrary tools. The separate MCP test
still uses an in-memory gateway. Before any live pilot, isolate provider
credentials in a separate executor and test scoped lookups with provider test
accounts, multiple tenants and concurrent restarts.
