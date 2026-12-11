import unittest

from paritydock.api import invoke
from paritydock.common import Fault
from paritydock.storage import Dock


class TestRecorder(unittest.TestCase):
    def setUp(self):
        self.dock = Dock(":memory:")
        self.addCleanup(self.dock.close)
        self.mark = dict(id="z", bank="p", tick=2)
        self.call("open", start=0, stop=20)
        self.call("slots", part="cells", rows=[dict(self.mark, payload="ac")])

    def call(self, action, **body):
        return invoke(self.dock, action, {"run": "run", **body})

    def span(self, identity, start, stop, bank="p"):
        return dict(id=identity, start=start, stop=stop, bank=bank)

    def test_clock_merges_adjacent_and_overlapping_intervals(self):
        spans = [self.span("first", 1, 4), self.span("second", 3, 5), self.span("third", 5, 9)]
        self.call("capture-busy", rows=spans[::-1])
        result = self.call("busy")
        self.assertEqual(result["banks"], {"p": [[1, 9]]})
        self.assertEqual(result["ticks"], {"p": 8})

    def test_half_open_busy_windows_are_bank_local(self):
        self.call("capture-busy", rows=[self.span("first", 3, 6)])
        self.assertIsNone(self.call("clock", tick=3, bank="q")["busy_span"])
        self.assertEqual(self.call("clock", tick=3, bank="p")["busy_span"], [3, 6])
        self.assertIsNone(self.call("clock", tick=6, bank="p")["busy_span"])

    def test_clock_window_splits_only_physical_subranges(self):
        self.call("capture-busy", rows=[self.span("first", 0, 4), self.span("next", 7, 11)])
        result = self.call("clock-window", bank="p", start=2, stop=10)
        self.assertEqual(result["busy_ticks"], 5)
        self.assertEqual(result["spans"][1], {"state": "live", "start": 4, "stop": 7})

    def test_pulse_replay_is_single_identity(self):
        self.call("capture-marks", rows=[self.mark, self.mark])
        self.call("seal")
        repeated = self.call("capture-marks", rows=[self.mark])
        self.assertEqual(repeated["accepted"], 0)
        self.assertEqual(self.call("pulses")["count"], 1)

    def test_wrong_pulse_tick_rolls_back_entire_write(self):
        with self.assertRaisesRegex(Fault, "pulse-slot-mismatch"):
            self.call("capture-marks", rows=[dict(self.mark, tick=3)])
        self.assertEqual(self.call("pulses")["rows"], [])

    def test_raw_recorder_log_preserves_original_spans(self):
        spans = [self.span("late", 2, 7), self.span("early", 1, 3)]
        self.call("capture-busy", rows=spans)
        rows = self.call("recorder-log")["rows"]
        self.assertEqual([row["id"] for row in rows], ["early", "late"])
        self.assertEqual(self.call("busy")["banks"], {"p": [[1, 7]]})

    def test_conflicting_busy_identity_replay_fails(self):
        self.call("capture-busy", rows=[self.span("original", 1, 2)])
        with self.assertRaisesRegex(Fault, "recorder-identity-conflict"):
            self.call("capture-busy", rows=[self.span("original", 2, 3)])
        self.assertEqual(self.call("busy")["ticks"], {"p": 1})

    def test_long_busy_span_covers_ticks_without_allocating_them(self):
        self.call("open", run="long", start=0, stop=2**39)
        self.call("capture-busy", run="long", rows=[self.span("bulk", 4, 2**38)])
        summary = self.call("busy", run="long")
        coverage = summary["coverage"]["p"]
        self.assertEqual(coverage["busy_ticks"], 2**38 - 4)
        self.assertEqual(coverage["live_ticks"], 2**38 + 4)
        window = self.call("clock-window", run="long", bank="p", start=2**38 - 1, stop=2**38 + 1)
        self.assertEqual(window["first_busy"], {"start": 2**38 - 1, "stop": 2**38})
