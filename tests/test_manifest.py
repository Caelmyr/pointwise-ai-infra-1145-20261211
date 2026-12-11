import unittest

from paritydock.api import invoke
from paritydock.common import Fault
from paritydock.storage import Dock
from support import routine, stage


class TestManifest(unittest.TestCase):
    def setUp(self):
        self.dock = Dock(":memory:")
        self.addCleanup(self.dock.close)
        routine(self.dock)
        self.original = stage(self.dock)

    def call(self, action, **body):
        return invoke(self.dock, action, {"load": "rack", **body})

    def withdraw(self, change="order", ids=("a0",), expected=1):
        return self.call("withdraw", expected=expected, change=change, ids=list(ids))

    def test_prepare_preserves_approved_order(self):
        self.assertEqual(self.original["revision"], 1)
        self.assertEqual(self.original["members"], ["a0", "a1", "a2", "b0", "b1", "b2"])
        self.assertEqual(self.original, self.call("stage", ticket="plan"))

    def test_removal_can_be_read_at_two_versions(self):
        change = self.withdraw(ids=("b0", "a0"))
        self.assertEqual(change["removed"], ["a0", "b0"])
        self.assertEqual(self.call("revision", revision=1)["members"], self.original["members"])
        self.assertEqual(self.call("revision", revision=2)["members"], change["members"])

    def test_stale_revision_does_not_change_load(self):
        self.withdraw()
        with self.assertRaisesRegex(Fault, "load-revision"):
            self.withdraw(change="competing", ids=("a1",))
        self.assertEqual(self.call("rack")["removed"], ["a0"])

    def test_amendment_retry_order_independent_and_immutable(self):
        first = self.withdraw(ids=("a1", "a0"))
        self.withdraw(change="later", ids=("b1",), expected=2)
        self.assertEqual(first, self.withdraw(ids=("a0", "a1")))
        self.assertEqual([item["revision"] for item in self.call("changes")["changes"]], [2, 3])

    def test_bad_member_is_atomic(self):
        with self.assertRaisesRegex(Fault, "not-on-rack"):
            self.withdraw(ids=("a0", "missing"))
        self.assertEqual(self.call("rack"), self.original)

    def test_distinguishes_withdrawn_live_and_unplanned(self):
        self.withdraw()
        observed = self.call("check-members", ids=["b0", "missing", "a0"])
        self.assertEqual(observed["members"]["a0"], {"state": "withdrawn", "withdrawn_at": 2})
        self.assertEqual(observed["members"]["b0"]["state"], "on-rack")
        self.assertEqual(observed["members"]["missing"]["state"], "unplanned")

    def test_one_ticket_cannot_be_staged_twice(self):
        with self.assertRaisesRegex(Fault, "ticket-already-staged"):
            self.call("stage", ticket="plan", load="second")
        listing = invoke(self.dock, "inventory", {"run": "shadow"})
        self.assertEqual(len(listing["racks"]), 1)

    def test_revision_diff_reports_only_removals_between_selected_versions(self):
        self.withdraw(ids=("a0", "b0"))
        self.withdraw(change="supplier-next", expected=2, ids=("a1",))
        result = self.call("difference", from_revision=2, to_revision=3)
        self.assertEqual(result["removed"], ["a1"])
        self.assertEqual(result["retained"], ["a2", "b1", "b2"])
        with self.assertRaisesRegex(Fault, "revision-order"):
            self.call("difference", from_revision=3, to_revision=2)
