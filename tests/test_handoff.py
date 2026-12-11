from pathlib import Path
import json
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from paritydock.api import invoke
from paritydock.common import Fault
from paritydock.storage import Dock
from support import routine, stage


class TestHandoff(unittest.TestCase):
    def setUp(self):
        self.dock = Dock(":memory:")
        self.addCleanup(self.dock.close)
        routine(self.dock)
        stage(self.dock)
        self.dispatch = {"load": "rack", "expected": 1, "dispatch": "send"}

    def call(self, action, **body):
        return invoke(self.dock, action, body)

    def test_initial_load_reaches_worker_queue(self):
        issued = self.call("dispatch", **self.dispatch)
        queue = self.call("queue")
        self.assertEqual(queue["ready"], [issued])
        self.assertEqual(queue["totals"], {"bundles": 1, "tensors": 6, "bytes": 12, "by_run": {"shadow": 6}})

    def test_different_requests_cannot_repeat_material(self):
        self.call("dispatch", **self.dispatch)
        stage(self.dock, ticket="second", load="second-rack", bank="a")
        with self.assertRaisesRegex(Fault, "already-sent"):
            self.call("dispatch", load="second-rack", expected=1, dispatch="again")
        self.assertEqual(self.call("queue", bank="a")["ready"], [])
        self.assertIsNone(self.call("rack", load="second-rack")["assignment"])

    def test_resending_same_intent_is_idempotent(self):
        issued = self.call("dispatch", **self.dispatch)
        self.assertEqual(self.call("dispatch", **self.dispatch), issued)
        with self.assertRaisesRegex(Fault, "dispatch-conflict"):
            self.call("dispatch", **dict(self.dispatch, expected=2))
        self.assertEqual(len(self.call("queue")["ready"]), 1)

    def test_valid_risk_after_small_withdrawal_sends_only_current_payload(self):
        self.call("withdraw", load="rack", expected=1, change="supplier", ids=["a0"])
        with self.assertRaisesRegex(Fault, "load-revision"):
            self.call("dispatch", **self.dispatch)
        result = self.call("dispatch", **dict(self.dispatch, expected=2))
        self.assertNotIn("a0", result["members"])
        fetched = self.call("fetch", dispatch="send")
        self.assertEqual(len(fetched["payload"]), 5)
        keys = self.call("delivered-members", run="shadow", ids=["a0", "a1"])
        self.assertEqual(keys["deliveries"], {"a0": None, "a1": "send"})

    def test_cannot_remove_after_worker_transfer(self):
        self.call("dispatch", **self.dispatch)
        with self.assertRaisesRegex(Fault, "load-dispatched"):
            self.call("withdraw", load="rack", expected=1, change="late", ids=["b0"])
        self.assertEqual(self.call("sent", run="shadow", id="b0")["dispatch"], "send")

    def test_transfer_log_follows_route(self):
        stage(self.dock, ticket="local", load="local-rack", bank="a")
        self.call("dispatch", load="local-rack", expected=1, dispatch="local-send")
        log = self.call("transfers", run="shadow", bank="a")
        self.assertEqual(log["bytes"], 6)
        self.assertEqual(log["deliveries"][0]["dispatch"], "local-send")
        self.assertEqual(self.call("transfers", run="shadow", bank="b")["deliveries"], [])

    def test_real_cli_reads_durable_transfer(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "shadow.sqlite"
            persistent = Dock(path)
            routine(persistent)
            stage(persistent)
            expected = invoke(persistent, "dispatch", self.dispatch)
            env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
            args = [sys.executable, "-B", "-m", "paritydock", "--db", str(path), "receipt", '{"dispatch":"send"}']
            child = subprocess.run(args, capture_output=True, text=True, env=env, timeout=6, check=True)
            self.assertEqual(json.loads(child.stdout), expected)

    def test_worker_queue_cursor_paginates_receipts_without_changing_order(self):
        self.call("dispatch", **dict(self.dispatch, dispatch="earlier"))
        routine(self.dock, run="another")
        self.call("book", run="another", ticket="p2", limit_bps=5000)
        self.call("stage", ticket="p2", load="rack2")
        self.call("dispatch", load="rack2", expected=1, dispatch="later")
        first = self.call("queue-page", count=1)
        second = self.call("queue-page", count=1, after=first["next"])
        self.assertEqual(first["rows"][0]["dispatch"], "earlier")
        self.assertEqual(second["rows"][0]["dispatch"], "later")
        self.assertIsNone(second["next"])

    def test_empty_current_manifest_never_writes_a_receipt(self):
        members = self.call("rack", load="rack")["members"]
        self.call("withdraw", load="rack", expected=1, change="all", ids=members)
        with self.assertRaisesRegex(Fault, "empty-load"):
            self.call("dispatch", **dict(self.dispatch, expected=2))
        self.assertEqual(self.call("queue")["ready"], [])
        with self.assertRaisesRegex(Fault, "dispatch-missing"):
            self.call("receipt", dispatch="send")
        self.assertIsNone(self.call("rack", load="rack")["assignment"])
