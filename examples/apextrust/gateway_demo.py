"""Exercise real ATP authorization and external execution on a fixed sandbox case.

Use a fresh sandbox provider per run. Each action is proposed by a different
credential under one signed root. The SQLite case ledger is a reference model
only. REVIEW in that model never overrides a gateway DENY.
"""

import json
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from ledger import Ledger

from atp_core import (
    ActionEnvelope,
    DecisionOutcome,
    PrincipalKind,
    PrincipalRef,
    ReasonCode,
)
from atp_gateway import GatewaySettings, Runtime, build_runtime
from atp_identity import DelegationRequest

TOOLS = ("refund", "credit", "replacement")
RESOURCE = "order:0418"
CENTS = 20000
Dispatch = Callable[[str, str, int], dict]


def _runtime(folder: Path) -> Runtime:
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
            database_path=":memory:",
            policy_file=str(policy),
            default_policy_set="commerce-v1",
            enforcement_mode="enforce",
            grant_signing_kid="",
            grant_keys_dir="",
            principal_keys_dir="",
            grant_signing_key="",
            operator_key="",
            external_tool_prefixes="mcp.",
        )
    )


def run_demo(dispatch: Dispatch, *, reconcile: Callable[[str], dict] | None = None) -> list[dict]:
    """Release only matching, signed grants to an isolated local test adapter."""
    with TemporaryDirectory() as temp, closing(_runtime(Path(temp))) as runtime:
        plane = runtime.trust_plane
        ledger = Ledger(Path(temp) / "reference.db")
        ledger.start("shop", RESOURCE, "buyer", 50000)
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
        rows = []
        for tool in TOOLS:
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
                    "amount": f"{CENTS // 100}.{CENTS % 100:02d}",
                    "currency": "USD",
                },
            )
            reference = ledger.submit("shop", RESOURCE, "buyer", key, tool, CENTS, agent.id, 0)
            auth = plane.authorize(envelope, caller)
            decision, grant = auth.decision, auth.execution_grant
            receipt = None
            if reference == "ALLOW" and decision.outcome is DecisionOutcome.ALLOW and grant:
                release = plane.execute(envelope, grant.token, caller)
                if (
                    release.status != "released"
                    or release.reason_code != ReasonCode.EXECUTION_RELEASED
                ):
                    raise RuntimeError("Gateway did not release the tool")
                # Query only. Never retry a side effect after a timeout.
                try:
                    result = dispatch(key, tool, CENTS)
                except TimeoutError:
                    if reconcile is None:
                        raise
                    result = reconcile(key)
                expected = {
                    "key": key,
                    "tool": tool,
                    "cents": CENTS,
                    "status": "POSTED",
                }
                receipt = result.get("receipt")
                if (
                    any(result.get(k) != v for k, v in expected.items())
                    or type(result.get("cents")) is not int
                    or type(receipt) is not int
                    or any(row["receipt"] == receipt for row in rows)
                    or receipt < 1
                ):
                    raise RuntimeError("Inconsistent sandbox receipt")
                plane.report_outcome(
                    grant.grant_id, caller, succeeded=True, summary={"receipt": receipt}
                )
            elif not (
                reference == "REVIEW"
                and decision.outcome is DecisionOutcome.DENY
                and decision.reason_code == ReasonCode.PAYMENT_EXCEEDS_BUDGET
                and grant is None
            ):
                raise RuntimeError(
                    f"Unexpected decision for {tool}: {reference} / {decision.reason_code}"
                )
            trace = plane.get_trace(envelope.trace_id)
            if not trace.integrity.valid:
                raise RuntimeError("Trace integrity check failed")
            rows.append(
                {
                    "tool": tool,
                    "cents": CENTS,
                    "outcome": decision.outcome.value,
                    "reason": decision.reason_code.value,
                    "trace_id": envelope.trace_id,
                    "receipt": receipt,
                    "ledger": reference,
                }
            )
        return rows


if __name__ == "__main__":
    from commerce import Commerce

    with TemporaryDirectory() as directory:
        print(json.dumps(run_demo(Commerce(Path(directory) / "sandbox.db").dispatch), indent=2))
