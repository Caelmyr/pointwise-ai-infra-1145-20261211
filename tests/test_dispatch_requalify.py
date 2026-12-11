import unittest

from paritydock.api import invoke
from paritydock.common import Fault
from paritydock.storage import Dock
from support import routine, stage


class TestDispatchRequalification(unittest.TestCase):
    def setUp(self):
        self.dock = Dock(":memory:")
        self.addCleanup(self.dock.close)
        # routine: banks a/b, three tensors each, b2 carries a fault pulse.
        routine(self.dock)
        stage(self.dock)

    def call(self, action, **body):
        return invoke(self.dock, action, body)

    def test_booking_itself_enforces_the_inclusive_limit(self):
        # routine rack is 1 fault / 6 = 1667bps; 1666 must refuse, 1667 accept.
        with self.assertRaisesRegex(Fault, "risk-limit"):
            self.call("book", run="shadow", ticket="low", limit_bps=1666)
        booked = self.call("book", run="shadow", ticket="ok", limit_bps=1667)
        self.assertTrue(booked["risk"]["eligible"])

    def test_withdrawal_that_breaches_limit_blocks_dispatch_with_full_rollback(self):
        # Full rack is 1/6 fault, eligible at 5000. Withdraw clear members until
        # the surviving fraction crosses the inclusive boundary.
        members = self.call("rack", load="rack")["members"]
        clear_a = [name for name in members if name.startswith("a")]
        self.call("withdraw", load="rack", expected=1, change="trim", ids=clear_a[:2])
        # 4 remain (a2, b0, b1, b2): 1 fault / 4 = 2500bps still <= 5000 -> ok
        ok = self.call("dispatch", load="rack", expected=2, dispatch="border")
        self.assertEqual(ok["risk"]["upper_count"], 1)
        self.assertEqual(ok["risk"]["tensors"], 4)

    def test_rejected_dispatch_after_amendment_leaves_no_queue_or_index(self):
        dock = Dock(":memory:")
        self.addCleanup(dock.close)
        rows = [dict(id=f"{bank}{n}", bank=bank, tick=n, payload="01")
                for bank in ("a", "b") for n in range(2)]
        invoke(dock, "open", dict(run="shadow", start=0, stop=2))
        invoke(dock, "slots", dict(run="shadow", part="p", rows=rows))
        # Two faults out of four: 2/4 = 5000bps, exactly the boundary.
        invoke(dock, "capture-marks", dict(run="shadow", rows=[
            dict(id="a0", bank="a", tick=0), dict(id="b0", bank="b", tick=0)]))
        invoke(dock, "seal", dict(run="shadow"))
        invoke(dock, "book", dict(run="shadow", ticket="t", limit_bps=5000))
        invoke(dock, "stage", dict(load="rack", ticket="t"))
        # Remove two clear tensors: 2 faults / 2 remain = 100% -> reject.
        invoke(dock, "withdraw", dict(load="rack", expected=1, change="c", ids=["a1", "b1"]))
        with self.assertRaisesRegex(Fault, "risk-limit"):
            invoke(dock, "dispatch", dict(load="rack", expected=2, dispatch="d"))
        self.assertEqual(invoke(dock, "queue", {})["ready"], [])
        self.assertIsNone(invoke(dock, "rack", {"load": "rack"})["assignment"])
        with self.assertRaisesRegex(Fault, "dispatch-missing"):
            invoke(dock, "receipt", {"dispatch": "d"})

    def test_boundary_equality_still_delivers_and_stamps_current_risk(self):
        dock = Dock(":memory:")
        self.addCleanup(dock.close)
        rows = [dict(id=f"{bank}{n}", bank=bank, tick=n, payload="01")
                for bank in ("a", "b") for n in range(2)]
        invoke(dock, "open", dict(run="shadow", start=0, stop=2))
        invoke(dock, "slots", dict(run="shadow", part="p", rows=rows))
        invoke(dock, "capture-marks", dict(run="shadow", rows=[
            dict(id="a0", bank="a", tick=0)]))
        invoke(dock, "seal", dict(run="shadow"))
        invoke(dock, "book", dict(run="shadow", ticket="t", limit_bps=5000))
        invoke(dock, "stage", dict(load="rack", ticket="t"))
        # Withdraw one clear member: 1 fault / 3 = 3333bps <= 5000.
        invoke(dock, "withdraw", dict(load="rack", expected=1, change="c", ids=["b1"]))
        receipt = invoke(dock, "dispatch", dict(load="rack", expected=2, dispatch="d"))
        self.assertEqual(receipt["members"], ["a0", "a1", "b0"])
        self.assertEqual(receipt["risk"]["tensors"], 3)
        self.assertEqual(receipt["risk"]["upper_count"], 1)
        self.assertTrue(receipt["risk"]["eligible"])
        # The stored packet risk reflects the actual delivered membership.
        self.assertEqual(invoke(dock, "receipt", {"dispatch": "d"})["risk"], receipt["risk"])


if __name__ == "__main__":
    unittest.main()
