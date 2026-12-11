"""Revision ledger showing exactly which tensors remain available for handoff."""
from ..common import Fault, stamp
from .contracts import check_version


def draft(name, ticket):
    return {"load": name, "ticket": ticket["request"]["ticket"], "stamp": ticket["stamp"],
            "revision": 1, "members": ticket["members"].copy(), "removed": [],
            "assignment": None, "changes": {}}


def subtract(load, revision, request, ids):
    intent = {"expected": revision, "ids": ids}
    signature = stamp(intent)
    original = load["changes"].get(request)
    if original is not None:
        if signature != original["intent"]:
            raise Fault("change-conflict", change=request)
        return original["result"]
    check_version(load, revision)
    previous = set(load["members"])
    difference = sorted(set(ids) - previous)
    if difference:
        raise Fault("not-on-rack", ids=difference)
    members = sorted(previous - set(ids))
    load["members"] = members
    load["removed"] = sorted(set(load["removed"]) | set(ids))
    load["revision"] += 1
    result = {"load": load["load"], "revision": load["revision"], "change": request,
              "removed": ids, "members": members}
    load["changes"][request] = {"intent": signature, "result": result}
    return result


def alterations(load):
    return [value["result"] for value in sorted(load["changes"].values(),
                                              key=lambda item: item["result"]["revision"])]


def at_revision(load, ticket, revision):
    if revision > load["revision"]:
        raise Fault("rack-revision-missing", revision=revision)
    members = ticket["members"] if revision == 1 else next(
        (item["members"] for item in alterations(load) if item["revision"] == revision), None)
    if members is None:
        raise Fault("rack-revision-missing", revision=revision)
    return {"load": load["load"], "ticket": load["ticket"], "revision": revision,
            "members": members, "removed": sorted(set(ticket["members"]) - set(members))}


def by_source(state, run, bank):
    rack = []
    for name, draft_load in sorted(state["loads"].items()):
        origin = state["tickets"][draft_load["ticket"]]
        request = origin["request"]
        if request["run"] != run or (bank is not None and request["bank"] != bank):
            continue
        rack.append({"load": name, "ticket": draft_load["ticket"], "revision": draft_load["revision"],
                     "available": len(draft_load["members"]), "withdrawn": len(draft_load["removed"]),
                     "assignment": draft_load["assignment"], "route": origin["route"]})
    return rack


def member_status(load, ticket, names):
    original = set(ticket["members"])
    live = set(load["members"])
    output = {}
    withdrawal = {}
    for step in alterations(load):
        for name in step["removed"]:
            withdrawal[name] = step["revision"]
    for name in sorted(names):
        if name in live:
            output[name] = {"state": "on-rack", "withdrawn_at": None}
        elif name in original:
            output[name] = {"state": "withdrawn", "withdrawn_at": withdrawal[name]}
        else:
            output[name] = {"state": "unplanned", "withdrawn_at": None}
    return output


def delta(before, after):
    earlier = set(before["members"])
    later = set(after["members"])
    return {"removed": sorted(earlier - later), "retained": sorted(earlier & later)}
