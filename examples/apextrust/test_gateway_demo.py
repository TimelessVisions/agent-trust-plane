"""Fail closed on incomplete or inconsistent provider evidence."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from commerce import Commerce
from gateway_demo import run_demo


class GatewayChecks(unittest.TestCase):
    def test_interruptions(self):
        for phase in ("before_commit", "after_commit"):
            with self.subTest(phase=phase), TemporaryDirectory() as folder:
                provider = Commerce(Path(folder) / "case.db")

                def dispatch(*args, service=provider, point=phase):
                    return service.dispatch(*args, interrupt=point)

                if phase == "before_commit":
                    with self.assertRaisesRegex(RuntimeError, "Inconsistent"):
                        run_demo(dispatch, reconcile=provider.reconcile)
                    self.assertEqual(provider.reconcile("0418-refund")["status"], "PENDING")
                    self.assertEqual(provider.reconcile("0418-credit")["status"], "UNKNOWN")
                else:
                    rows = run_demo(dispatch, reconcile=provider.reconcile)
                    self.assertEqual([row["receipt"] for row in rows], [1, 2, None])

    def test_invalid_proof_stops_execution(self):
        for bad in [
            {"key": "another"},
            {"cents": 20000.0},
            {"receipt": 1},
            {"tool": "other"},
            {"receipt": 0},
            {"status": "PENDING"},
        ]:
            with self.subTest(bad=bad), TemporaryDirectory() as folder:
                provider = Commerce(Path(folder) / "case.db")

                def altered(*args, service=provider, fields=bad):
                    return service.dispatch(*args) | fields

                with self.assertRaisesRegex(RuntimeError, "Inconsistent"):
                    run_demo(altered)
                self.assertEqual(provider.reconcile("0418-replacement")["status"], "UNKNOWN")
