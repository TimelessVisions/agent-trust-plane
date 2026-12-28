# ApexTrust · One limit across three tools

A local experiment in checking compensation across agents. A refund, store credit and replacement share a single case budget. The simulator prices each at face value in USD cents. Each action posts immediately to SQLite or stays pending for a manager. An approval applies once to the stored request and can exceed the cap. It expires after 300 simulated seconds or becomes stale if another action changes the committed balance.

## Run with Python 3.12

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

## Boundaries and next integration

Standalone reference implementation. No ATP gateway calls, real users, external writes or payments. The harness supplies trusted identity, clock, case mapping and valuation. Only valid scoped requests and recorded reviews appear in the event table. SQLite serializes writers on one file. No distributed or provider-side exactly-once guarantee.

Next, map a trusted merchant and order to an ATP delegation. Use existing grant reservations and role-checked approvals. Run these traces against a mock MCP server in shadow mode, compare decisions and record disagreement. Exercise a provider timeout between dispatch and receipt, then reconcile before any retry. Keep live writes disabled until that path and independent review are complete.
