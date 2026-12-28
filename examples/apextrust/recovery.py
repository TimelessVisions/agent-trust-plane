"""Crash recovery for a single sandbox order. Trusted operator process only.

The ATP execution trace is the durable release journal. Recovery can look up
receipts and report matching outcomes, but has no dispatch callback.
"""

import json
import os
import secrets
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from commerce import Commerce
from gateway_demo import RESOURCE, TOOLS

from atp_audit import EventType
from atp_core import ActionEnvelope, DecisionOutcome, PrincipalKind, PrincipalRef, ReasonCode
from atp_gateway import GatewaySettings, build_runtime
from atp_gateway.grant_keys import generate_grant_key
from atp_identity import DelegationRequest, FilePrincipalKeys


def initialize(folder):
    (folder / "kid").write_text(generate_grant_key(folder / "keys"))
    FilePrincipalKeys(folder / "people").generate("manager")


def persistent(folder):
    policy = folder / "case.yaml"
    rules = [
        {
            "id": f"{tool}-fields",
            "kind": "argument_required",
            "applies_to": {"tool": "mcp.commerce", "action": tool},
            "arguments": ["amount", "currency", "key"],
        }
        for tool in TOOLS
    ]
    spec = {"version": "commerce-v1", "rules": rules}
    policy.write_text(json.dumps({"version": 1, "policy_sets": [spec]}), encoding="utf-8")
    return build_runtime(
        GatewaySettings(
            _env_file=None,
            database_path=str(folder / "gateway.db"),
            policy_file=str(policy),
            default_policy_set="commerce-v1",
            enforcement_mode="enforce",
            grant_signing_kid=(folder / "kid").read_text(),
            grant_keys_dir=str(folder / "keys"),
            principal_keys_dir=str(folder / "people"),
            grant_signing_key="",
            operator_key=secrets.token_urlsafe(48),
            external_tool_prefixes="mcp.",
        )
    )


def issue(runtime):
    plane = runtime.trust_plane
    owner = PrincipalRef(kind=PrincipalKind.HUMAN, id="manager")
    expiry = plane.clock() + timedelta(minutes=5)
    root_body = {
        "label": "Case 0418",
        "grantor": owner.model_dump(mode="json"),
        "grantee": owner.model_dump(mode="json"),
        "resource_scope": [RESOURCE],
        "capabilities": [f"case:{t}" for t in TOOLS],
        "constraints": {
            "budget": {
                "amount": {"currency": "USD", "amount": "500.00"},
                "period": "day",
            }
        },
        "expires_at": expiry.isoformat(),
    }
    signed = runtime.root_signer()(root_body)
    root = plane.issue_delegation(DelegationRequest.model_validate(signed))

    return root


def proposal(plane, root, tool, cents):
    owner = root.grantor
    expiry = root.expires_at
    agent = PrincipalRef(kind=PrincipalKind.AGENT, id=f"agent-{tool}")
    capability = f"case:{tool}"
    child = plane.issue_delegation(
        DelegationRequest(
            label=tool,
            grantor=owner,
            grantee=agent,
            parent_grant_id=root.grant_id,
            resource_scope=(RESOURCE,),
            capabilities=frozenset([capability]),
            expires_at=expiry,
        )
    )
    _, token = plane.credentials.issue(agent, label=tool, expires_at=expiry)
    caller = plane.credentials.authenticate(token)
    key = f"0418-{tool}"
    envelope = ActionEnvelope(
        principal=owner,
        agent=agent,
        delegation_grant_id=child.grant_id,
        capability=capability,
        tool="mcp.commerce",
        action=tool,
        resource=RESOURCE,
        arguments={
            "key": key,
            "amount": f"{cents // 100}.{cents % 100:02d}",
            "currency": "USD",
        },
    )

    return envelope, caller, plane.authorize(envelope, caller)


def recover(plane, trace_id, lookup):
    """Reconcile only the fixed USD refund, never settle from an agent assertion."""
    view = plane.get_trace(trace_id)
    action = view.envelope
    if (
        not view.integrity.valid
        or not action
        or not view.decision
        or (
            view.decision.outcome != DecisionOutcome.ALLOW
            or action.resource != RESOURCE
            or action.tool != "mcp.commerce"
            or action.action != "refund"
            or action.capability != "case:refund"
            or action.agent.id != "agent-refund"
            or action.arguments != {"key": "0418-refund", "amount": "200.00", "currency": "USD"}
        )
    ):
        raise ValueError("Unexpected or invalid release trace")
    releases = [e for e in view.events if e.event_type == EventType.EXECUTION_RELEASED]
    if len(releases) != 1:
        raise ValueError("Expected one release")
    grant_id = releases[0].payload["grant_id"]
    result = lookup(action.arguments["key"])
    if not isinstance(result, dict) or result.get("status") != "POSTED":
        return "HELD"
    receipt = result.get("receipt")
    if (
        set(result) != {"key", "tool", "cents", "receipt", "status"}
        or result.get("key") != "0418-refund"
        or result.get("tool") != "refund"
        or type(result.get("cents")) is not int
        or result["cents"] != 20000
        or type(receipt) is not int
        or receipt <= 0
    ):
        raise ValueError("Receipt mismatch")
    for e in view.events:
        if e.event_type == EventType.EXECUTION_COMPLETED:
            if (
                e.payload.get("grant_id") != grant_id
                or e.payload.get("reported_by") != "operator"
                or e.payload.get("summary") != {"receipt": receipt}
            ):
                raise ValueError("Conflicting completion")
            return "ALREADY_CONFIRMED"
        if e.event_type == EventType.EXECUTION_FAILED:
            return "HELD"
    plane.report_outcome(
        grant_id, None, succeeded=True, operator=True, summary={"receipt": receipt}
    )
    return "CONFIRMED"


def crash(folder, point):
    runtime = persistent(folder)
    root = issue(runtime)
    plane = runtime.trust_plane
    action, caller, auth = proposal(plane, root, "refund", 20000)
    if not auth.execution_grant:
        raise RuntimeError(auth.decision.reason_code)
    release = plane.execute(action, auth.execution_grant.token, caller)
    if release.reason_code != ReasonCode.EXECUTION_RELEASED:
        raise RuntimeError(release.reason_code)
    if point == "after_release":
        os._exit(42)
    provider = Commerce(folder / "provider.db")
    try:
        provider.dispatch("0418-refund", "refund", 20000, interrupt=point)
    except TimeoutError:
        os._exit(42)
    raise RuntimeError("Interruption did not fire")


def exercise(folder, point):
    initialize(folder)
    worker = subprocess.run([sys.executable, __file__, "--worker", str(folder), point], timeout=30)
    if worker.returncode != 42:
        raise RuntimeError("Worker did not stop at requested boundary")
    provider = Commerce(folder / "provider.db")
    with closing(persistent(folder)) as runtime:
        plane = runtime.trust_plane
        (summary,) = plane.list_traces()
        tid = summary.trace_id
        trace = plane.get_trace(tid)
        child = plane.get_delegation(trace.envelope.delegation_grant_id)
        root = plane.get_delegation(child.parent_grant_id)
        first = recover(plane, tid, provider.reconcile)
    with closing(persistent(folder)) as runtime:
        plane = runtime.trust_plane
        again = recover(plane, tid, provider.reconcile)
        trace = plane.get_trace(tid)
        completions = sum(e.event_type == EventType.EXECUTION_COMPLETED for e in trace.events)
        if not trace.integrity.valid:
            raise RuntimeError("Invalid recovered trace")
        _, _, over = proposal(plane, root, "credit", 30001)
        if over.execution_grant or over.decision.reason_code != ReasonCode.PAYMENT_EXCEEDS_BUDGET:
            raise RuntimeError("Restart lost reserved or settled spend")
        action, caller, exact = proposal(plane, root, "replacement", 30000)
        if not exact.execution_grant:
            raise RuntimeError("Remaining balance unavailable")
        plane.revoke_delegation(root.grant_id)
        blocked = plane.execute(action, exact.execution_grant.token, caller)
        if blocked.status == "released" or blocked.reason_code != ReasonCode.DELEGATION_REVOKED:
            raise RuntimeError(f"Unexpected revocation result {blocked}")
    with closing(sqlite3.connect(folder / "provider.db")) as db:
        rows = db.execute("SELECT key,tool,cents FROM commerce_provider").fetchall()
        intents = db.execute("SELECT count(*) FROM commerce_intent").fetchone()[0]
    posted = point == "after_commit"
    expected = ("CONFIRMED", "ALREADY_CONFIRMED") if posted else ("HELD", "HELD")
    if (
        rows != ([("0418-refund", "refund", 20000)] if posted else [])
        or intents != int(point != "after_release")
        or completions != int(posted)
        or (first, again) != expected
    ):
        raise RuntimeError("Inconsistent restart evidence")
    return dict(
        crash=point,
        recovery=first,
        repeat=again,
        provider_writes=len(rows),
        completions=completions,
        trace_id=tid,
        over_limit=over.decision.reason_code.value,
        revoked=blocked.reason_code.value,
    )


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        crash(Path(sys.argv[2]), sys.argv[3])
    else:
        results = []
        for point in ("after_release", "before_commit", "after_commit"):
            with TemporaryDirectory() as tmp:
                results.append(exercise(Path(tmp), point))
        print(json.dumps(results, indent=2))
