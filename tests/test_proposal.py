import unittest

from paritydock.api import invoke
from paritydock.common import Fault
from paritydock.storage import Dock
from support import routine


class TestProposal(unittest.TestCase):
    def setUp(self):
        self.dock = Dock(":memory:")
        self.addCleanup(self.dock.close)
        routine(self.dock)
        self.request = {"ticket": "t", "run": "shadow", "limit_bps": 5000}

    def call(self, action, **body):
        return invoke(self.dock, action, body)

    def test_basis_points_compare_without_rounding(self):
        below = self.call("assess", **dict(self.request, bank="b", limit_bps=3333))
        above = self.call("assess", **dict(self.request, bank="b", limit_bps=3334))
        self.assertFalse(below["risk"]["eligible"])
        self.assertTrue(above["risk"]["eligible"])

    def test_empty_group_cannot_book_even_at_full_limit(self):
        with self.assertRaisesRegex(Fault, "risk-limit"):
            self.call("book", **self.request, bank="missing")
        self.assertEqual(self.call("booked", run="shadow")["tickets"], [])

    def test_ticket_retry_preserves_frozen_basis(self):
        issued = self.call("book", **self.request)
        self.assertEqual(issued, self.call("book", **self.request))
        self.assertEqual(issued, self.call("ticket", ticket="t"))
        self.assertEqual(self.call("support", ticket="t", id="b2")["state"], "fault")

    def test_same_ticket_name_cannot_change_routing(self):
        self.call("book", **self.request)
        with self.assertRaisesRegex(Fault, "ticket-conflict"):
            self.call("book", **self.request, bank="a")
        self.assertEqual(self.call("ticket", ticket="t")["route"], "joint")

    def test_comparison_does_not_create_tickets(self):
        comparison = self.call("compare", **dict(self.request, limit_bps=2000))
        self.assertEqual(comparison["banks_eligible"], ["a"])
        self.assertEqual(comparison["banks_held"], ["b"])
        self.assertTrue(comparison["joint"]["eligible"])
        self.assertEqual(self.call("booked", run="shadow")["tickets"], [])

    def test_headroom_uses_integer_capacity(self):
        self.call("book", **dict(self.request, bank="b", limit_bps=6000))
        remaining = self.call("headroom", ticket="t")
        self.assertEqual((remaining["allowed"], remaining["headroom"]), (1, 0))

    def test_staged_ticket_remains_visible_under_its_bank(self):
        self.call("book", **self.request, bank="a")
        self.call("stage", load="cargo", ticket="t")
        tickets = self.call("booked", run="shadow", bank="a")["tickets"]
        self.assertEqual(tickets[0]["load"], "cargo")
        self.assertEqual(self.call("booked", run="shadow", bank="b")["tickets"], [])

    def test_ticket_partition_checks_include_unbookable_banks(self):
        self.call("book", **dict(self.request, limit_bps=2500))
        result = self.call("booked-partitions", ticket="t")
        self.assertTrue(result["banks"]["a"]["risk"]["eligible"])
        self.assertFalse(result["banks"]["b"]["risk"]["eligible"])
        selected = self.call("ticket-evidence", ticket="t", ids=["b2", "a2", "other"])
        self.assertEqual(selected["verdicts"], {"a2": {"state": "clear", "bank": "a"},
                                                "b2": {"state": "fault", "bank": "b"}})
