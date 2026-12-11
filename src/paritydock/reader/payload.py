"""Reopen a queue receipt as bytes with independent checksum verification."""
import hashlib

from ..common import Fault, stamp
from ..handoff.contracts import get_receipt


def checked(state, request, route):
    delivery = get_receipt(state, request)
    if delivery["route"] != route:
        raise Fault("worker-route-mismatch", route=route)
    if stamp({key: value for key, value in delivery.items() if key != "digest"}) != delivery["digest"]:
        raise Fault("delivery-corrupted", dispatch=request)
    return delivery


def material(delivery):
    combined = hashlib.sha256()
    members = verify_cargo(delivery)
    rows = []
    for row in members:
        raw = bytes.fromhex(row["payload"])
        combined.update(len(raw).to_bytes(4, "big"))
        combined.update(raw)
        current = {**row, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        rows.append(current)
    result = {key: delivery[key] for key in ("dispatch", "load", "run", "route", "digest", "revision")}
    return {**result, "payload": rows, "payload_digest": combined.hexdigest(),
            "bytes": sum(row["bytes"] for row in rows)}


def cargo_span(delivery, offset, count):
    limit = len(delivery["payload"])
    if offset >= limit:
        raise Fault("cargo-offset", offset=offset, limit=limit)
    end = min(offset + count, limit)
    sub = {**delivery, "payload": delivery["payload"][offset:end]}
    part = material(sub)
    part["offset"] = offset
    part["next"] = end if end < limit else None
    part["total"] = limit
    part["count"] = end - offset
    return part


def summary(delivery):
    profile = {}
    for row in delivery["payload"]:
        bank = row["bank"]
        counts = profile.setdefault(bank, {"tensors": 0, "bytes": 0})
        counts["tensors"] += 1
        counts["bytes"] += len(row["payload"]) // 2
    return {"dispatch": delivery["dispatch"], "route": delivery["route"],
            "digest": delivery["digest"], "banks": dict(sorted(profile.items())),
            "tensors": len(delivery["payload"])}


def worker_log(state, route, worker):
    confirmations = []
    for dispatch in state["queues"].get(route, ()):
        entry = state["acks"].get(dispatch)
        if entry is not None and entry["worker"] == worker:
            confirmations.append(entry)
    return confirmations


def verify_cargo(delivery):
    members = delivery["payload"]
    if not members:
        raise Fault("no-delivered-cargo", dispatch=delivery["dispatch"])
    names = [row["id"] for row in members]
    if len(names) != len(set(names)):
        raise Fault("duplicate-delivered-cargo", dispatch=delivery["dispatch"])
    if names != sorted(names):
        raise Fault("cargo-order", dispatch=delivery["dispatch"])
    return members


def pending_cargo(state, route):
    refs = state["queues"].get(route, [])
    info = []
    for reference in refs:
        if reference in state["acks"]:
            continue
        pack = checked(state, reference, route)
        info.append({"dispatch": reference, "load": pack["load"], "run": pack["run"],
                     "tensors": len(pack["payload"])})
    return info


def receipt_census(state, route):
    counts = {"confirmed": 0, "pending": 0, "pending_bytes": 0}
    for name in state["queues"].get(route, ()):
        if name in state["acks"]:
            counts["confirmed"] += 1
        else:
            counts["pending"] += 1
            pack = checked(state, name, route)
            counts["pending_bytes"] += sum(len(row["payload"]) // 2 for row in pack["payload"])
    return counts


def read_one(delivery, identity):
    for row in verify_cargo(delivery):
        if row["id"] == identity:
            return material({**delivery, "payload": [row]})["payload"][0]
    raise Fault("tensor-not-delivered", id=identity)
