"""Named parity-dock operations shared by both outside transports."""
from .bounds import service as bounds
from .common import Fault
from .handoff import service as handoff
from .handoff.shift import shift
from .manifest import service as manifest
from .proposal import service as proposal
from .reader import service as reader
from .recorder import service as recorder
from .roster import service as roster


ASK = {
    "roster": roster.roster,
    "profile": roster.profile,
    "tensor": roster.tensor,
    "busy": recorder.read_busy,
    "pulses": recorder.pulses,
    "clock": recorder.read_tick,
    "clock-window": recorder.clock_window,
    "recorder-log": recorder.recorder_log,
    "diagnose": bounds.report,
    "finding": bounds.focus,
    "slice": bounds.clock_slice,
    "evidence": bounds.evidence,
    "juxtapose": bounds.juxtapose,
    "assess": proposal.assess,
    "compare": proposal.compare_banks,
    "ticket": proposal.read_ticket,
    "booked": proposal.booked,
    "support": proposal.support,
    "headroom": proposal.headroom,
    "booked-partitions": proposal.booked_partitions,
    "ticket-evidence": proposal.evidence_set,
    "rack": manifest.rack,
    "changes": manifest.history,
    "revision": manifest.revision,
    "check-members": manifest.check_members,
    "difference": manifest.difference,
    "inventory": manifest.inventory,
    "receipt": handoff.receipt,
    "queue": handoff.queue,
    "sent": handoff.delivery_for_tensor,
    "transfers": handoff.transfers,
    "queue-page": handoff.queue_page,
    "delivered-members": handoff.delivered_members,
    "fetch": reader.fetch,
    "acknowledged": reader.acknowledged,
    "pending": reader.pending,
    "trace": reader.trace,
    "segment": reader.segment,
    "cargo": reader.inspect,
    "worker-receipts": reader.worker_receipts,
    "worker-census": reader.worker_census,
}
GIVE = {
    "open": roster.open_run,
    "slots": roster.load_slots,
    "capture-busy": recorder.capture_busy,
    "capture-marks": recorder.capture_marks,
    "seal": roster.seal,
    "book": proposal.book,
    "stage": manifest.stage,
    "withdraw": manifest.withdraw,
    "dispatch": handoff.dispatch,
    "shift": shift,
    "confirm": reader.confirm,
}


def invoke(dock, action, body):
    operation = (ASK | GIVE).get(action)
    if operation is None:
        raise Fault("route-missing", action=action)
    return dock.call(operation, body, action in GIVE)


def directory():
    return {"GET": ["/healthz", "/routes"], "POST": [f"/dock/{action}" for action in sorted(ASK | GIVE)]}
