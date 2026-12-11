import unittest

from paritydock.api import invoke
from paritydock.common import Fault
from paritydock.storage import Dock


class TestRoster(unittest.TestCase):
    def setUp(self):
        self.dock = Dock(":memory:")
        self.addCleanup(self.dock.close)
        self.row = {"id": "tile", "bank": "gpu", "tick": 1, "payload": "Fc00"}
        self.call("open", run="r", start=0, stop=4)

    def call(self, action, **body):
        return invoke(self.dock, action, {"run": "r", **body})

    def test_normalizes_binary_representation(self):
        self.call("slots", part="p", rows=[self.row])
        receipt = self.call("tensor", id="tile")
        self.assertEqual(receipt["row"]["payload"], "fc00")
        summary = self.call("profile")
        self.assertEqual(summary["banks"]["gpu"], {"bytes": 2, "count": 1, "first": 1, "last": 1})

    def test_retries_return_original_part(self):
        receipt = self.call("slots", part="p", rows=[self.row])
        new_row = dict(self.row, id="other", tick=2)
        self.call("slots", part="second", rows=[self.row, new_row])
        self.call("seal")
        actual = self.call("slots", part="p", rows=[self.row, self.row])
        self.assertEqual(receipt, actual)
        self.assertEqual(actual["total"], 1)

    def test_two_identities_cannot_occupy_one_cell(self):
        self.call("slots", part="p", rows=[self.row])
        with self.assertRaisesRegex(Fault, "roster-cell-occupied"):
            self.call("slots", part="second", rows=[dict(self.row, id="shadow")])
        self.assertEqual(self.call("roster")["rows"][0]["id"], "tile")
        self.assertEqual(len(self.call("roster")["rows"]), 1)

    def test_same_tick_in_a_second_bank_is_distinct(self):
        self.call("slots", part="p", rows=[self.row, dict(self.row, id="other", bank="gpu2")])
        requested = self.call("roster", bank="gpu2")
        self.assertEqual(requested["banks"], {"gpu": 1, "gpu2": 1})
        self.assertEqual([row["id"] for row in requested["rows"]], ["other"])

    def test_physical_end_tick_excluded(self):
        with self.assertRaisesRegex(Fault, "bad-integer"):
            self.call("slots", part="p", rows=[dict(self.row, tick=4)])
        self.call("slots", part="p", rows=[dict(self.row, tick=0)])
        self.assertEqual(self.call("roster")["rows"][0]["tick"], 0)

    def test_seal_blocks_unseen_parts(self):
        self.call("slots", part="p", rows=[self.row])
        original = self.call("seal")
        with self.assertRaisesRegex(Fault, "run-sealed"):
            self.call("slots", part="fresh", rows=[self.row])
        self.assertEqual(self.call("seal"), original)

    def test_conflicting_payload_does_not_replace_slot(self):
        self.call("slots", part="p", rows=[self.row])
        with self.assertRaisesRegex(Fault, "roster-identity-conflict"):
            self.call("slots", part="second", rows=[dict(self.row, payload="00")])
        self.assertEqual(self.call("tensor", id="tile")["row"]["payload"], "fc00")

    def test_empty_view_preserves_bank_filter(self):
        self.call("slots", part="p", rows=[self.row])
        absent = self.call("roster", bank="unrecognized")
        self.assertEqual(absent["rows"], [])
        self.assertEqual(absent["banks"], {"gpu": 1})

    def test_reordering_overlapping_shards_has_same_sealed_roster(self):
        other = dict(self.row, id="second", tick=3, payload="bb")
        third = dict(self.row, id="third", tick=1, bank="next", payload="cc")
        self.call("open", run="inverse", start=0, stop=4)
        self.call("slots", part="one", rows=[self.row, other, third])
        self.call("slots", run="inverse", part="last", rows=[third, other])
        self.call("slots", run="inverse", part="first", rows=[other, self.row])
        left = self.call("roster")
        right = self.call("roster", run="inverse")
        self.assertEqual(left["rows"], right["rows"])
        self.assertEqual(left["banks"], right["banks"])
        self.assertEqual(self.call("seal")["tensors"], self.call("seal", run="inverse")["tensors"])
