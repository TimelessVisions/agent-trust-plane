"""Negative and repeated confirmation checks against persistent ATP."""

from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from recovery import initialize, issue, persistent, proposal, recover

from atp_audit import EventType


class RecoveryTests(TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        initialize(folder)
        runtime = self.enterContext(closing(persistent(folder)))
        self.plane = runtime.trust_plane
        self.root = issue(runtime)
        self.action, self.caller, auth = proposal(self.plane, self.root, "refund", 20000)
        self.tid = self.action.trace_id
        self.grant = auth.execution_grant
        self.row = dict(key="0418-refund", tool="refund", status="POSTED", receipt=1, cents=20000)

    def release(self):
        self.assertEqual(
            self.plane.execute(self.action, self.grant.token, self.caller).status, "released"
        )

    def completed(self):
        trace = self.plane.get_trace(self.tid)
        self.assertTrue(trace.integrity.valid)
        return sum(e.event_type == EventType.EXECUTION_COMPLETED for e in trace.events)

    def test_authorized_only(self):
        with self.assertRaises(ValueError):
            recover(self.plane, self.tid, lambda key: self.fail("premature lookup"))
        self.assertEqual(self.completed(), 0)

    def test_malformed(self):
        self.release()
        for patch in (
            dict(key="other"),
            dict(currency="EUR"),
            dict(tool="credit"),
            dict(cents=19999),
            dict(cents=20000.0),
            dict(receipt=True),
            dict(receipt=0),
            dict(receipt=None),
        ):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                recover(self.plane, self.tid, lambda key, p=patch: self.row | p)
        self.assertEqual(self.completed(), 0)
        self.assertEqual(recover(self.plane, self.tid, lambda key: self.row), "CONFIRMED")
        with self.assertRaises(ValueError):
            recover(self.plane, self.tid, lambda key: self.row | dict(receipt=2))
        self.assertEqual(self.completed(), 1)

    def test_unavailable(self):
        self.release()

        def unavailable(key):
            raise TimeoutError

        with self.assertRaises(TimeoutError):
            recover(self.plane, self.tid, unavailable)
        self.assertEqual(self.completed(), 0)
        _, _, auth = proposal(self.plane, self.root, "credit", 30001)
        self.assertIsNone(auth.execution_grant)
        self.assertEqual(auth.decision.reason_code.value, "PAYMENT_EXCEEDS_BUDGET")

    def test_other_action(self):
        action, caller, auth = proposal(self.plane, self.root, "credit", 20000)
        self.plane.execute(action, auth.execution_grant.token, caller)
        with self.assertRaises(ValueError):
            recover(self.plane, action.trace_id, lambda key: self.fail("wrong operation"))
