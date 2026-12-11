"""Build the material actually sent, joined against the sealed tensor roster."""
from ..bounds.census import readings
from ..common import Fault, stamp
from ..proposal.limits import grade
from ..roster.contracts import frozen, shutter
from .contracts import route_bank


def payload(shadow, load, ticket):
    if ticket["seal"] != shadow["seal"] or ticket["stamp"] != load["stamp"]:
        raise Fault("source-stamp-mismatch")
    route = ticket["route"]
    bank = route_bank(route)
    material = []
    for name in load["members"]:
        row = shadow["slots"].get(name)
        if row is None or (bank is not None and row["bank"] != bank):
            raise Fault("bad-material", id=name)
        material.append(row.copy())
    if not material:
        raise Fault("empty-load")
    return material


def prepare(state, load, ticket, dispatch):
    shadow = frozen(shutter(state, ticket["request"]["run"]))
    material = payload(shadow, load, ticket)
    # Qualification is re-derived for the members actually handed over; a prior
    # booking never carries an amended package past the inclusive risk limit.
    evidence = {item.tensor: item.state for item in readings(shadow)}
    risk = grade(evidence, load["members"], ticket["request"]["limit_bps"])
    if not risk["eligible"]:
        raise Fault("risk-limit", risk=risk, load=load["load"], revision=load["revision"])
    packet = {"dispatch": dispatch, "ticket": load["ticket"], "load": load["load"],
              "revision": load["revision"], "route": ticket["route"],
              "run": ticket["request"]["run"], "seal": ticket["seal"],
              "risk": risk, "manifest_stamp": ticket["stamp"],
              "payload": material}
    return {**packet, "digest": stamp(packet)}


def summary(delivery):
    result = {key: value for key, value in delivery.items() if key != "payload"}
    result["members"] = [item["id"] for item in delivery["payload"]]
    return result


def source_index(state, run, names):
    delivered = state["sent"].get(run, {})
    return {name: delivered.get(name) for name in sorted(names)}


def transfer_log(state, run, route):
    units = []
    for pack in state["dispatches"].values():
        if pack["run"] != run or (route is not None and pack["route"] != route):
            continue
        units.append({"dispatch": pack["dispatch"], "route": pack["route"],
                      "revision": pack["revision"], "seal": pack["seal"], "digest": pack["digest"],
                      "tensors": len(pack["payload"]), "bytes": sum(len(row["payload"]) // 2 for row in pack["payload"])})
    return sorted(units, key=lambda item: item["dispatch"])


def prevent_reuse(state, pack):
    sent = state["sent"].get(pack["run"], {})
    repeated = sorted(row["id"] for row in pack["payload"] if row["id"] in sent)
    if repeated:
        raise Fault("already-sent", ids=repeated)


def transfer(state, load, pack):
    dispatch = pack["dispatch"]
    state["dispatches"][dispatch] = pack
    state["queues"].setdefault(pack["route"], []).append(dispatch)
    delivered = state["sent"].setdefault(pack["run"], {})
    delivered.update({row["id"]: dispatch for row in pack["payload"]})
    load["assignment"] = dispatch


def verify_index(state, pack):
    route = pack["route"]
    name = pack["dispatch"]
    if name not in state["queues"].get(route, ()):
        raise Fault("dispatch-not-indexed", dispatch=name)
    indexes = source_index(state, pack["run"], [item["id"] for item in pack["payload"]])
    if any(value != name for value in indexes.values()):
        raise Fault("tensor-not-indexed", dispatch=name)
    return pack


def queue_totals(packs):
    result = {"bundles": 0, "tensors": 0, "bytes": 0, "by_run": {}}
    for pack in packs:
        tensors = len(pack["payload"])
        length = sum(len(row["payload"]) // 2 for row in pack["payload"])
        result["bundles"] += 1
        result["tensors"] += tensors
        result["bytes"] += length
        run = pack["run"]
        result["by_run"][run] = result["by_run"].get(run, 0) + tensors
    return result


def packet_check(pack):
    source = {key: value for key, value in pack.items() if key != "digest"}
    if stamp(source) != pack["digest"]:
        raise Fault("dispatch-checksum", dispatch=pack["dispatch"])
    return pack


def queue_range(packs, after, count):
    candidates = sorted(packs, key=lambda item: item["dispatch"])
    matches = [pack for pack in candidates if after is None or pack["dispatch"] > after]
    rows = [summary(pack) for pack in matches[:count]]
    return {"rows": rows, "next": rows[-1]["dispatch"] if len(matches) > count else None}
