"""Commit previously booked tensor material to its worker queue."""
from ..common import integer, record, token
from ..manifest.contracts import check_version, current
from ..proposal.contracts import stored
from .contracts import delivery_filter, dispatch_args, get_receipt, index_args, receipt_args, retry, route_args
from .packing import packet_check, prepare, prevent_reuse, queue_range, queue_totals, source_index, summary, transfer, transfer_log, verify_index


def dispatch(state, body):
    name, revision, request = dispatch_args(body)
    previous = state["dispatches"].get(request)
    if previous is not None:
        return summary(retry(previous, name, revision, request))
    load = current(state, name)
    check_version(load, revision)
    ticket = stored(state, load["ticket"])
    pack = prepare(state, load, ticket, request)
    prevent_reuse(state, pack)
    transfer(state, load, pack)
    return summary(pack)


def receipt(state, body):
    return summary(packet_check(verify_index(state, get_receipt(state, receipt_args(body)))))


def queue(state, body):
    route = route_args(body)
    packs = [state["dispatches"][identity] for identity in state["queues"].get(route, [])]
    return {"route": route, "ready": [summary(pack) for pack in packs],
            "totals": queue_totals(packs)}


def delivery_for_tensor(state, body):
    record(body, ("run", "id"))
    run = token(body["run"], "run")
    name = token(body["id"], "id")
    reference = state["sent"].get(run, {}).get(name)
    return {"run": run, "id": name, "dispatch": reference}


def transfers(state, body):
    run, route = delivery_filter(body)
    transfers = transfer_log(state, run, route)
    return {"run": run, "scope": route, "deliveries": transfers,
            "tensors": sum(item["tensors"] for item in transfers),
            "bytes": sum(item["bytes"] for item in transfers)}


def delivered_members(state, body):
    run, names = index_args(body)
    return {"run": run, "deliveries": source_index(state, run, names)}


def queue_page(state, body):
    record(body, ("count",), ("after", "bank"))
    route = route_args({"bank": body["bank"]} if "bank" in body else {})
    after = token(body["after"], "after") if "after" in body else None
    count = integer(body["count"], "count", low=1, high=1024)
    packs = (state["dispatches"][name] for name in state["queues"].get(route, ()))
    return {"route": route, **queue_range(packs, after, count)}
