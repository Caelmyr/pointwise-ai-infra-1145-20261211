import unittest

from paritydock.api import invoke
from paritydock.common import Fault
from paritydock.storage import Dock
from support import routine


class TestBounds(unittest.TestCase):
    def setUp(self):
        self.dock = Dock(":memory:")
        self.addCleanup(self.dock.close)
        routine(self.dock)

    def call(self, action, **body):
        return invoke(self.dock, action, body)

    def test_normal_report_counts_real_pulses(self):
        report = self.call("diagnose", run="shadow")
        self.assertEqual(report["totals"]["upper"], [1, 6])
        self.assertEqual(report["totals"]["lower"], [1, 6])
        self.assertEqual(report["banks"]["a"]["parity_errors"], 0)

    def test_one_bank_uses_its_own_denominator(self):
        result = self.call("diagnose", run="shadow", bank="b")
        self.assertEqual(result["totals"]["upper"], [1, 3])
        self.assertEqual({row["bank"] for row in result["rows"]}, {"b"})

    def test_empty_bank_has_no_numeric_rate(self):
        result = self.call("diagnose", run="shadow", bank="empty")
        self.assertIsNone(result["totals"]["upper"])
        self.assertEqual(result["rows"], [])

    def test_single_finding_retains_pulse_identity(self):
        result = self.call("finding", run="shadow", id="b2")
        self.assertEqual(result["finding"]["state"], "fault")
        self.assertEqual(result["finding"]["tick"], 2)

    def test_time_slice_is_half_open(self):
        result = self.call("slice", run="shadow", start=1, stop=2)
        self.assertEqual([row["id"] for row in result["rows"]], ["a1", "b1"])
        self.assertEqual(result["totals"]["upper"], [0, 1])

    def test_evidence_view_exposes_simultaneous_banks(self):
        result = self.call("evidence", run="shadow")
        self.assertEqual(result["identities"]["fault"], ["b2"])
        self.assertEqual(result["clock"][2]["banks"]["b"]["id"], "b2")

    def test_unsealed_run_has_no_statistical_report(self):
        self.call("open", run="live", start=0, stop=4)
        with self.assertRaisesRegex(Fault, "run-unsealed"):
            self.call("diagnose", run="live")

    def test_equivalent_frozen_data_has_same_profile(self):
        routine(self.dock, run="copy")
        compared = self.call("juxtapose", left="shadow", right="copy")
        self.assertTrue(compared["same_dashboard"])
        self.assertEqual(compared["changed_findings"], [])

    def test_a_busy_span_without_tensor_is_only_a_dashboard_observation(self):
        self.call("open", run="third", start=0, stop=5)
        row = {"bank": "a", "tick": 0, "id": "first", "payload": "ab"}
        self.call("slots", run="third", part="new", rows=[row])
        busy = {"id": "last-write", "bank": "a", "start": 3, "stop": 5}
        self.call("capture-busy", run="third", rows=[busy])
        self.call("seal", run="third")
        result = self.call("diagnose", run="third")
        self.assertEqual(result["dashboard"]["busy_ticks"], {"a": 2})
        self.assertEqual(result["totals"]["upper"], [0, 1])

    def test_empty_clock_slice_keeps_null_rates_and_real_scope(self):
        result = self.call("slice", run="shadow", start=10, stop=11, bank="a")
        self.assertEqual(result["scope"], "a")
        self.assertEqual(result["totals"]["tensors"], 0)
        self.assertIsNone(result["totals"]["upper"])
        self.assertIsNone(result["totals"]["lower"])

    def test_a_real_failure_pulse_still_identifies_its_tensor_during_busy(self):
        row = {"bank": "x", "tick": 0, "id": "recorded", "payload": "ab"}
        self.call("open", run="buffered", start=0, stop=3)
        self.call("slots", run="buffered", part="new", rows=[row])
        self.call("capture-busy", run="buffered", rows=[dict(id="busy", bank="x", start=0, stop=2)])
        self.call("capture-marks", run="buffered", rows=[{k: v for k, v in row.items() if k != "payload"}])
        self.call("seal", run="buffered")
        result = self.call("diagnose", run="buffered")
        self.assertEqual(result["rows"][0]["state"], "fault")
        self.assertEqual(result["totals"]["lower"], [1, 1])
        self.assertEqual(result["totals"]["upper"], [1, 1])
