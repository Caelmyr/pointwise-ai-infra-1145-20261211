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

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
WRAPPER = ROOT / "scripts" / "pdock.py"


def load_json(name):
    return json.loads((EXAMPLES / name).read_bytes())


def build(dock, busy_file):
    roster = load_json("roster.json")
    marks = load_json("marks.json")
    busy = load_json(busy_file)
    invoke(dock, "open", dict(run="shadow", start=10, stop=15))
    invoke(dock, "slots", roster)
    invoke(dock, "capture-marks", marks)
    invoke(dock, "capture-busy", busy)
    return invoke(dock, "seal", dict(run="shadow"))


class TestExampleCaptures(unittest.TestCase):
    def setUp(self):
        self.idle = Dock(":memory:")
        self.blind = Dock(":memory:")
        self.addCleanup(self.idle.close)
        self.addCleanup(self.blind.close)
        build(self.idle, "idle.json")
        build(self.blind, "blind.json")

    def diagnose(self, dock, **scope):
        return invoke(dock, "diagnose", {"run": "shadow", **scope})

    def test_dashboards_match_but_risk_intervals_and_seals_differ(self):
        idle = self.diagnose(self.idle)
        blind = self.diagnose(self.blind)
        self.assertEqual(idle["dashboard"], blind["dashboard"])
        self.assertEqual(idle["dashboard"], {"tensors": 8, "pulses": 2,
                                             "busy_ticks": {"bank-a": 0, "bank-b": 1}})
        self.assertNotEqual(idle["seal"], blind["seal"])
        # The physical divergence is exactly b2 at (bank-b, tick 13).
        idle_b2 = next(r for r in idle["rows"] if r["id"] == "b2")
        blind_b2 = next(r for r in blind["rows"] if r["id"] == "b2")
        self.assertEqual((idle_b2["state"], idle_b2["busy_span"]), ("clear", None))
        self.assertEqual((blind_b2["state"], blind_b2["busy_span"]), ("unknown", [13, 14]))
        self.assertEqual(blind["totals"]["lower"], [1, 4])
        self.assertEqual(blind["totals"]["upper"], [3, 8])
        self.assertEqual(blind["banks"]["bank-b"]["upper"], [3, 4])
        self.assertEqual(idle["banks"]["bank-b"]["upper"], [1, 2])

    def test_blind_split_holds_bank_b_while_idle_delivers_everything(self):
        blind_shift = invoke(self.blind, "shift", dict(
            run="shadow", limit_bps=5000, dispatch="night"))
        self.assertEqual([d["dispatch"] for d in blind_shift["delivered"]], ["night-bank-a"])
        self.assertEqual([h["bank"] for h in blind_shift["held"]], ["bank-b"])
        idle_shift = invoke(self.idle, "shift", dict(
            run="shadow", limit_bps=5000, dispatch="calm"))
        self.assertEqual({d["dispatch"] for d in idle_shift["delivered"]},
                         {"calm-bank-a", "calm-bank-b"})
        self.assertEqual(idle_shift["held"], [])

    def test_blind_joint_delivery_is_the_other_compliant_commitment(self):
        result = invoke(self.blind, "shift", dict(
            run="shadow", limit_bps=5000, dispatch="joint-1", policy="joint"))
        self.assertEqual(len(result["delivered"]), 1)
        self.assertEqual(result["delivered"][0]["route"], "joint")
        self.assertEqual(len(result["delivered"][0]["members"]), 8)


class TestWarehouseAmendments(unittest.TestCase):
    def fresh(self):
        dock = Dock(":memory:")
        self.addCleanup(dock.close)
        build(dock, "blind.json")
        invoke(dock, "book", dict(run="shadow", ticket="daily", limit_bps=5000))
        invoke(dock, "stage", dict(load="rack", ticket="daily"))
        return dock

    def test_withdraw_three_rejects_dispatch_without_any_partial_commit(self):
        dock = self.fresh()
        amendment = load_json("withdraw-three.json")
        result = invoke(dock, "withdraw", amendment)
        self.assertEqual(result["revision"], 2)
        self.assertEqual(result["members"], ["a3", "b0", "b1", "b2", "b3"])
        # Current revision fails the inclusive limit (3/5 > 1/2).
        with self.assertRaisesRegex(Fault, "risk-limit"):
            invoke(dock, "dispatch", dict(load="rack", expected=2, dispatch="day-one"))
        # The earlier signed revision never grants an automatic delivery.
        with self.assertRaisesRegex(Fault, "load-revision"):
            invoke(dock, "dispatch", dict(load="rack", expected=1, dispatch="day-one"))
        # No warehouse assignment, queue entry, delivery index or receipt.
        self.assertIsNone(invoke(dock, "rack", {"load": "rack"})["assignment"])
        self.assertEqual(invoke(dock, "queue", {})["ready"], [])
        index = invoke(dock, "delivered-members",
                       {"run": "shadow", "ids": ["a3", "b0", "b1", "b2", "b3"]})
        self.assertTrue(all(value is None for value in index["deliveries"].values()))
        with self.assertRaisesRegex(Fault, "dispatch-missing"):
            invoke(dock, "receipt", {"dispatch": "day-one"})

    def test_withdraw_two_delivers_at_the_equal_boundary_and_freezes_the_ticket(self):
        dock = self.fresh()
        invoke(dock, "withdraw", load_json("withdraw-two.json"))
        receipt = invoke(dock, "dispatch", dict(load="rack", expected=2, dispatch="day-two"))
        self.assertEqual(receipt["members"], ["a2", "a3", "b0", "b1", "b2", "b3"])
        self.assertEqual((receipt["risk"]["upper_count"], receipt["risk"]["tensors"]), (3, 6))
        # A worker pulls the surviving material; withdrawn tensors are absent.
        fetched = invoke(dock, "fetch", {"dispatch": "day-two"})
        self.assertEqual([r["id"] for r in fetched["payload"]], receipt["members"])
        self.assertNotIn("a0", [r["id"] for r in fetched["payload"]])
        # Original ticket remains frozen at its full eight-tensor membership.
        ticket = invoke(dock, "ticket", {"ticket": "daily"})
        self.assertEqual(len(ticket["members"]), 8)
        # Repeated intent reads the original record; a conflicting repeat fails.
        self.assertEqual(invoke(dock, "dispatch",
                                dict(load="rack", expected=2, dispatch="day-two")), receipt)
        with self.assertRaisesRegex(Fault, "dispatch-conflict"):
            invoke(dock, "dispatch", dict(load="rack", expected=1, dispatch="day-two"))
        # A successful ticket can never be rewritten by a later withdrawal.
        with self.assertRaisesRegex(Fault, "load-dispatched"):
            invoke(dock, "withdraw",
                   dict(load="rack", expected=2, change="late", ids=["b3"]))


@unittest.skipUnless(WRAPPER.exists(), "isolated wrapper missing")
class TestCliAndHttpContract(unittest.TestCase):
    def env(self):
        return dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

    def cli(self, db, action, body):
        args = [sys.executable, "-I", str(WRAPPER), "--db", str(db), action, json.dumps(body)]
        child = subprocess.run(args, capture_output=True, text=True, env=self.env(), timeout=10)
        if child.returncode:
            self.fail(child.stderr)
        return json.loads(child.stdout)

    def test_persistent_cli_shift_survives_reopen_and_retry_is_idempotent(self):
        with TemporaryDirectory() as folder:
            db = Path(folder) / "dock.sqlite"
            for action, body in [
                ("open", dict(run="shadow", start=10, stop=15)),
                ("slots", load_json("roster.json")),
                ("capture-marks", load_json("marks.json")),
                ("capture-busy", load_json("blind.json")),
                ("seal", dict(run="shadow")),
            ]:
                self.cli(db, action, body)
            first = self.cli(db, "shift", dict(run="shadow", limit_bps=5000, dispatch="night"))
            # Reopen the database in a brand-new process and repeat the duty request.
            second = self.cli(db, "shift", dict(run="shadow", limit_bps=5000, dispatch="night"))
            self.assertEqual(first, second)
            queue = self.cli(db, "queue", {"bank": "bank-a"})
            self.assertEqual([p["dispatch"] for p in queue["ready"]], ["night-bank-a"])
            fetched = self.cli(db, "fetch", {"dispatch": "night-bank-a", "bank": "bank-a"})
            self.assertEqual(len(fetched["payload"]), 4)
            receipt = self.cli(db, "receipt", {"dispatch": "night-bank-a"})
            self.assertEqual(receipt["digest"], fetched["digest"])

    def test_http_gateway_serves_the_shift_action(self):
        with TemporaryDirectory() as folder:
            db = Path(folder) / "dock.sqlite"
            dock = Dock(db)
            build(dock, "blind.json")
            dock.close()
            command = [sys.executable, "-I", str(WRAPPER), "--db", str(db),
                       "serve", "--port", "0"]
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, env=self.env()) as app:
                try:
                    port = json.loads(app.stdout.readline())["port"]
                    addr = f"http://127.0.0.1:{port}"
                    body = json.dumps(dict(run="shadow", limit_bps=5000,
                                           dispatch="web")).encode()
                    with urlopen(Request(addr + "/dock/shift", data=body), timeout=5) as resp:
                        result = json.load(resp)
                    self.assertEqual([d["dispatch"] for d in result["delivered"]], ["web-bank-a"])
                    with urlopen(addr + "/routes", timeout=5) as resp:
                        self.assertIn("/dock/shift", json.load(resp)["POST"])
                finally:
                    app.terminate()
                    app.wait(timeout=3)

    def test_http_fault_returns_unsuccessful_status_with_json(self):
        dock = Dock(":memory:")
        self.addCleanup(dock.close)
        status, reply = handle(dock, "/dock/shift",
                               {"run": "ghost", "limit_bps": 5000, "dispatch": "x"})
        self.assertEqual(status, 404)
        self.assertEqual(reply["error"], "run-missing")


if __name__ == "__main__":
    unittest.main()
