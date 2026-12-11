import unittest

from paritydock.api import invoke
from paritydock.common import Fault
from paritydock.storage import Dock


class TestBusyDiagnosis(unittest.TestCase):
    def setUp(self):
        self.dock = Dock(":memory:")
        self.addCleanup(self.dock.close)
        self.rows = [
            dict(id="a0", bank="a", tick=0, payload="01"),
            dict(id="a1", bank="a", tick=1, payload="02"),
            dict(id="a2", bank="a", tick=2, payload="03"),
            dict(id="b0", bank="b", tick=0, payload="04"),
        ]
        invoke(self.dock, "open", dict(run="r", start=0, stop=3))
        invoke(self.dock, "slots", dict(run="r", part="p", rows=self.rows))

    def call(self, action, **body):
        return invoke(self.dock, action, {"run": "r", **body})

    def seal_with(self, busy=(), marks=()):
        if busy:
            self.call("capture-busy", rows=list(busy))
        if marks:
            self.call("capture-marks", rows=list(marks))
        self.call("seal")

    def finding(self, report, name):
        return next(row for row in report["rows"] if row["id"] == name)

    def test_missing_pulse_inside_busy_span_is_unknown_with_span(self):
        self.seal_with(busy=[dict(id="w", bank="a", start=1, stop=2)])
        report = self.call("diagnose")
        self.assertEqual(self.finding(report, "a1")["state"], "unknown")
        self.assertEqual(self.finding(report, "a1")["busy_span"], [1, 2])
        self.assertEqual(report["totals"]["uncertain"], 1)
        self.assertEqual(report["totals"]["lower"], [0, 1])
        self.assertEqual(report["totals"]["upper"], [1, 4])

    def test_busy_tick_without_tensor_is_not_a_reading(self):
        # Busy interval [2,3) on bank b covers tick 2 where bank b has no tensor.
        self.seal_with(busy=[dict(id="w", bank="b", start=2, stop=3)])
        report = self.call("diagnose")
        self.assertEqual(report["dashboard"]["tensors"], 4)
        self.assertEqual(report["totals"]["tensors"], 4)
        self.assertEqual(report["totals"]["uncertain"], 0)
        self.assertEqual(self.finding(report, "b0")["state"], "clear")

    def test_real_pulse_is_fault_even_while_busy(self):
        pulse = dict(id="a1", bank="a", tick=1)
        self.seal_with(busy=[dict(id="w", bank="a", start=0, stop=3)], marks=[pulse])
        report = self.call("diagnose")
        item = self.finding(report, "a1")
        self.assertEqual(item["state"], "fault")
        self.assertEqual(item["busy_span"], [0, 3])
        # a0 and a2 are busy without pulses -> unknown; the pulsed a1 stays fault.
        self.assertEqual(report["totals"]["parity_errors"], 1)
        self.assertEqual(report["totals"]["uncertain"], 2)
        self.assertEqual(report["totals"]["lower"], [1, 4])
        self.assertEqual(report["totals"]["upper"], [3, 4])

    def test_bank_scoped_upper_bound_uses_busy_evidence(self):
        self.seal_with(busy=[dict(id="w", bank="a", start=1, stop=3)])
        report = self.call("diagnose", bank="a")
        self.assertEqual(report["totals"]["tensors"], 3)
        self.assertEqual(report["totals"]["upper"], [2, 3])
        self.assertEqual(self.finding(report, "a0")["state"], "clear")
        self.assertEqual(self.finding(report, "a2")["state"], "unknown")

    def test_overlapping_busy_reports_merge_before_classifying(self):
        self.seal_with(busy=[dict(id="w1", bank="a", start=0, stop=2),
                             dict(id="w2", bank="a", start=1, stop=3)])
        report = self.call("diagnose", bank="a")
        self.assertEqual([self.finding(report, f"a{i}")["state"] for i in range(3)],
                         ["unknown", "unknown", "unknown"])

    def test_live_tick_without_pulse_is_cleared_not_unknown(self):
        self.seal_with(busy=[dict(id="w", bank="a", start=2, stop=3)])
        report = self.call("diagnose")
        self.assertEqual(self.finding(report, "a0")["state"], "clear")
        self.assertEqual(self.finding(report, "a2")["state"], "unknown")


if __name__ == "__main__":
    unittest.main()
