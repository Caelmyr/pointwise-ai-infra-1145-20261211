import unittest

from paritydock.api import invoke
from paritydock.common import Fault
from paritydock.storage import Dock


def capture(dock, run, busy, marks=("b0", "b1"), banks=("a", "b"), size=4):
    rows = [dict(id=f"{bank}{n}", bank=f"bank-{bank}", tick=10 + n + (1 if n >= 2 else 0),
                 payload=f"{n:02x}{ord(bank):02x}")
            for bank in banks for n in range(size)]
    invoke(dock, "open", dict(run=run, start=10, stop=15))
    invoke(dock, "slots", dict(run=run, part="main", rows=rows))
    if marks:
        invoke(dock, "capture-marks", dict(run=run, rows=[
            dict(id=name, bank=f"bank-{name[0]}", tick=10 + int(name[1:])) for name in marks]))
    if busy:
        invoke(dock, "capture-busy", dict(run=run, rows=[dict(busy)]))
    invoke(dock, "seal", dict(run=run))
    return rows


class TestShift(unittest.TestCase):
    def setUp(self):
        self.dock = Dock(":memory:")
        self.addCleanup(self.dock.close)

    def call(self, action, **body):
        return invoke(self.dock, action, body)

    def make(self, name, busy):
        # b2 sits at tick 13 in bank-b; a busy [13,14) on bank-b makes it unknown.
        return capture(self.dock, name, busy)

    def test_split_default_delivers_qualified_bank_and_holds_the_other(self):
        self.make("blind", dict(id="buf", bank="bank-b", start=13, stop=14))
        result = self.call("shift", run="blind", limit_bps=5000, dispatch="night")
        self.assertEqual(result["policy"], "split")
        self.assertEqual([d["dispatch"] for d in result["delivered"]], ["night-bank-a"])
        self.assertEqual(result["delivered"][0]["route"], "bank:bank-a")
        self.assertEqual(result["delivered"][0]["members"],
                         ["a0", "a1", "a2", "a3"])
        self.assertEqual([h["bank"] for h in result["held"]], ["bank-b"])
        self.assertFalse(result["held"][0]["risk"]["eligible"])
        # Joint worker gets nothing; only the independent bank-a queue is filled.
        self.assertEqual(self.call("queue")["ready"], [])
        self.assertEqual(len(self.call("queue", bank="bank-b")["ready"]), 0)
        ready = self.call("queue", bank="bank-a")["ready"]
        self.assertEqual([p["dispatch"] for p in ready], ["night-bank-a"])
        # The alternative commitment is honestly priced.
        self.assertEqual(result["alternative"]["policy"], "joint")
        self.assertTrue(result["alternative"]["eligible"])
        self.assertEqual(result["alternative"]["risk"]["upper_count"], 3)

    def test_joint_policy_merges_banks_for_the_combined_worker_only(self):
        self.make("blind", dict(id="buf", bank="bank-b", start=13, stop=14))
        result = self.call("shift", run="blind", limit_bps=5000, dispatch="j", policy="joint")
        self.assertEqual(len(result["delivered"]), 1)
        packet = result["delivered"][0]
        self.assertEqual(packet["route"], "joint")
        self.assertEqual(len(packet["members"]), 8)
        # Independent bank queues stay empty; combined worker holds the full set.
        self.assertEqual(self.call("queue", bank="bank-a")["ready"], [])
        self.assertEqual(self.call("queue")["totals"]["tensors"], 8)
        self.assertEqual(result["alternative"]["policy"], "split")
        self.assertEqual(result["alternative"]["eligible_banks"], ["bank-a"])
        self.assertEqual(result["alternative"]["held_banks"], ["bank-b"])

    def test_repeated_shift_intent_is_idempotent_and_conflicts_fail(self):
        self.make("blind", dict(id="buf", bank="bank-b", start=13, stop=14))
        body = dict(run="blind", limit_bps=5000, dispatch="night")
        first = self.call("shift", **body)
        second = self.call("shift", **body)
        self.assertEqual(first, second)
        self.assertEqual(len(self.call("queue", bank="bank-a")["ready"]), 1)
        with self.assertRaisesRegex(Fault, "shift-conflict"):
            self.call("shift", run="blind", limit_bps=4000, dispatch="night")
        with self.assertRaisesRegex(Fault, "bad-policy"):
            self.call("shift", run="blind", limit_bps=5000, dispatch="x", policy="sideways")

    def test_no_qualified_material_is_held_without_writing_any_package(self):
        # Every bank has a sole tensor with a fault: nothing can meet 5000bps.
        capture(self.dock, "bad", busy=None, marks=("x0", "y0"), banks=("x", "y"), size=1)
        result = self.call("shift", run="bad", limit_bps=5000, dispatch="hold")
        self.assertEqual(result["delivered"], [])
        self.assertEqual({h["bank"] for h in result["held"]}, {"bank-x", "bank-y"})
        self.assertEqual(self.call("queue")["ready"], [])
        self.assertEqual(self.call("queue", bank="bank-x")["ready"], [])
        with self.assertRaisesRegex(Fault, "dispatch-missing"):
            self.call("receipt", dispatch="hold-bank-x")
        # Retrying still creates nothing.
        self.assertEqual(self.call("shift", run="bad", limit_bps=5000, dispatch="hold")["delivered"], [])
        self.assertEqual(self.call("queue")["ready"], [])

    def test_worker_receives_real_bytes_and_cannot_cross_routes(self):
        self.make("blind", dict(id="buf", bank="bank-b", start=13, stop=14))
        self.call("shift", run="blind", limit_bps=5000, dispatch="night")
        fetched = self.call("fetch", dispatch="night-bank-a", bank="bank-a")
        self.assertEqual([r["id"] for r in fetched["payload"]], ["a0", "a1", "a2", "a3"])
        self.assertEqual(fetched["bytes"], 8)
        with self.assertRaisesRegex(Fault, "worker-route-mismatch"):
            self.call("fetch", dispatch="night-bank-a")
        ack = self.call("confirm", dispatch="night-bank-a", bank="bank-a",
                        worker="w1", digest=fetched["digest"])
        self.assertEqual(ack["worker"], "w1")

    def test_idle_capture_qualifies_both_banks_under_split(self):
        # Busy [12,13) on bank-b covers a tick that has no tensor, so b2 stays clear.
        self.make("idle", dict(id="buf", bank="bank-b", start=12, stop=13))
        result = self.call("shift", run="idle", limit_bps=5000, dispatch="calm")
        self.assertEqual({d["route"] for d in result["delivered"]},
                         {"bank:bank-a", "bank:bank-b"})
        self.assertEqual(result["held"], [])
        self.assertEqual(len(self.call("queue", bank="bank-b")["ready"]), 1)


if __name__ == "__main__":
    unittest.main()
