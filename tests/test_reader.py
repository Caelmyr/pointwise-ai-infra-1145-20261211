from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.request import Request, urlopen

from paritydock.__main__ import handle
from paritydock.api import invoke
from paritydock.common import Fault
from paritydock.storage import Dock
from support import routine, stage


@contextmanager
def gateway(db):
    command = [sys.executable, "-B", "-m", "paritydock", "--db", str(db), "serve", "--port", "0"]
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env) as app:
        try:
            address = json.loads(app.stdout.readline())["port"]
            yield f"http://127.0.0.1:{address}"
        finally:
            app.terminate()
            app.wait(timeout=3)


class TestReader(unittest.TestCase):
    def setUp(self):
        self.dock = Dock(":memory:")
        self.addCleanup(self.dock.close)
        routine(self.dock)
        stage(self.dock, bank="a")
        self.ticket = self.call("dispatch", load="rack", expected=1, dispatch="sent")

    def call(self, action, **body):
        return invoke(self.dock, action, body)

    def fetch(self, action="fetch", **extra):
        return self.call(action, dispatch="sent", bank="a", **extra)

    def test_joint_worker_does_not_read_local_bundle(self):
        with self.assertRaisesRegex(Fault, "worker-route-mismatch"):
            self.call("fetch", dispatch="sent")
        material = self.fetch()
        self.assertEqual([item["payload"] for item in material["payload"]], ["0061", "0161", "0261"])

    def test_chunked_material_has_next_offset_and_stable_receipt(self):
        first = self.fetch("segment", offset=0, count=2)
        second = self.fetch("segment", offset=first["next"], count=5)
        self.assertEqual(first["payload"] + second["payload"], self.fetch()["payload"])
        self.assertEqual(first["digest"], second["digest"])
        self.assertIsNone(second["next"])

    def test_receipt_requires_matching_digest(self):
        with self.assertRaisesRegex(Fault, "confirmation-digest"):
            self.fetch("confirm", worker="worker", digest="0" * 64)
        self.assertIsNone(self.call("acknowledged", dispatch="sent")["ack"])
        self.assertEqual(self.call("pending", bank="a")["pending"], ["sent"])

    def test_fetch_and_confirmation_keep_original_material(self):
        read = self.fetch()
        ack = self.fetch("confirm", worker="worker", digest=read["digest"])
        self.assertEqual(ack, self.fetch("confirm", worker="worker", digest=read["digest"]))
        self.assertEqual(self.call("pending", bank="a")["pending"], [])
        self.assertEqual(self.call("worker-receipts", worker="worker", bank="a")["acks"], [ack])
        self.assertEqual(self.fetch(), read)

    def test_trace_and_cargo_totals_reflect_payload(self):
        package = self.fetch("cargo")
        self.assertEqual(package["banks"]["a"], {"bytes": 6, "tensors": 3})
        observed = self.fetch("trace", id="a1")["tensor"]
        self.assertEqual(observed, self.fetch()["payload"][1])

    def test_router_known_and_unknown_actions(self):
        status, result = handle(self.dock, "/dock/fetch", {"dispatch": "sent", "bank": "a"})
        self.assertEqual(status, 200)
        self.assertEqual(result, self.fetch())
        failure, reply = handle(self.dock, "/dock/not-present", {})
        self.assertEqual((failure, reply["error"]), (404, "route-missing"))

    def test_real_http_reads_binary_material(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "shared.sqlite"
            dock = Dock(path)
            routine(dock)
            stage(dock, bank="a")
            dispatch = {"load": "rack", "expected": 1, "dispatch": "sent"}
            invoke(dock, "dispatch", dispatch)
            with gateway(path) as addr:
                with urlopen(addr + "/healthz", timeout=3) as response:
                    self.assertTrue(json.load(response)["ready"])
                args = json.dumps({"dispatch": "sent", "bank": "a"}).encode()
                with urlopen(Request(addr + "/dock/fetch", data=args), timeout=3) as response:
                    self.assertEqual(json.load(response), self.fetch())

    def test_census_tracks_pending_bytes_per_worker_route(self):
        initial = self.call("worker-census", bank="a")
        self.assertEqual(initial, {"route": "bank:a", "confirmed": 0, "pending": 1, "pending_bytes": 6})
        digest = self.fetch()["digest"]
        self.fetch("confirm", worker="a-reader", digest=digest)
        cleared = self.call("worker-census", bank="a")
        self.assertEqual(cleared["confirmed"], 1)
        self.assertEqual(cleared["pending_bytes"], 0)
        self.assertEqual(self.call("worker-census")["confirmed"], 0)

    def test_fetch_segment_rejects_end_offset_and_sends_final_count(self):
        first = self.fetch("segment", offset=0, count=2)
        self.assertEqual(first["count"], 2)
        tail = self.fetch("segment", offset=2, count=2)
        self.assertEqual(tail["count"], 1)
        self.assertEqual(tail["total"], 3)
        with self.assertRaisesRegex(Fault, "cargo-offset"):
            self.fetch("segment", offset=3, count=1)
