"""Serve genuine package payload and worker confirmation independently of planning."""
from ..common import Fault
from ..handoff.contracts import get_receipt, receipt_args, route_args
from .contracts import confirm_args, fetch_args, segment_args, trace_args, worker_scope
from .payload import cargo_span, checked, material, pending_cargo, read_one, receipt_census, summary, worker_log


def fetch(state, body):
    dispatch, route = fetch_args(body)
    return material(checked(state, dispatch, route))


def confirm(state, body):
    dispatch, route, worker, digest = confirm_args(body)
    delivery = checked(state, dispatch, route)
    if delivery["digest"] != digest:
        raise Fault("confirmation-digest", dispatch=dispatch)
    previous = state["acks"].get(dispatch)
    receipt = {"dispatch": dispatch, "route": route, "worker": worker, "digest": digest}
    if previous is not None:
        if previous != receipt:
            raise Fault("confirmation-conflict", dispatch=dispatch)
        return previous
    state["acks"][dispatch] = receipt
    return receipt


def acknowledged(state, body):
    reference = receipt_args(body)
    get_receipt(state, reference)
    return {"dispatch": reference, "ack": state["acks"].get(reference)}


def pending(state, body):
    route = route_args(body)
    work = pending_cargo(state, route)
    return {"route": route, "pending": [row["dispatch"] for row in work], "cargo": work}


def trace(state, body):
    dispatch, route, name = trace_args(body)
    delivery = checked(state, dispatch, route)
    return {"dispatch": dispatch, "digest": delivery["digest"], "tensor": read_one(delivery, name)}


def segment(state, body):
    dispatch, route, offset, count = segment_args(body)
    return cargo_span(checked(state, dispatch, route), offset, count)


def inspect(state, body):
    dispatch, route = fetch_args(body)
    return summary(checked(state, dispatch, route))


def worker_receipts(state, body):
    worker, route = worker_scope(body)
    return {"worker": worker, "route": route, "acks": worker_log(state, route, worker)}


def worker_census(state, body):
    route = route_args(body)
    return {"route": route, **receipt_census(state, route)}
