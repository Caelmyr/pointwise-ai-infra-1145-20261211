"""Book a physical load and record supplier withdrawals before dispatch."""
from ..common import Fault, array, record, token
from ..proposal.contracts import stored
from .contracts import amendment, current, draft_order, identity, rack_scope, validate_source, version_args, view
from .membership import alterations, at_revision, by_source, delta, draft, member_status, subtract


def stage(state, body):
    name, ticket_name = draft_order(body)
    ticket = stored(state, ticket_name)
    previous = state["loads"].get(name)
    if previous is not None:
        if previous["ticket"] != ticket_name:
            raise Fault("load-conflict", load=name)
        return view(previous)
    if ticket_name in state["racks"]:
        raise Fault("ticket-already-staged", load=state["racks"][ticket_name])
    load = draft(name, ticket)
    state["loads"][name] = load
    state["racks"][ticket_name] = name
    return view(load)


def withdraw(state, body):
    name, version, request, ids = amendment(body)
    load = current(state, name)
    validate_source(load, stored(state, load["ticket"]))
    return subtract(load, version, request, ids)


def rack(state, body):
    return view(current(state, identity(body)))


def history(state, body):
    load = current(state, identity(body))
    return {"load": load["load"], "changes": alterations(load)}


def revision(state, body):
    name, version = version_args(body)
    load = current(state, name)
    ticket = stored(state, load["ticket"])
    validate_source(load, ticket)
    return at_revision(load, ticket, version)


def inventory(state, body):
    run, bank = rack_scope(body)
    return {"run": run, "bank": bank, "racks": by_source(state, run, bank)}


def check_members(state, body):
    record(body, ("load", "ids"))
    name = token(body["load"], "load")
    requested = [token(item, "id") for item in array(body["ids"], "ids")]
    if len(set(requested)) != len(requested):
        raise Fault("member-query-repeated")
    load = current(state, name)
    ticket = stored(state, load["ticket"])
    validate_source(load, ticket)
    return {"load": name, "revision": load["revision"],
            "members": member_status(load, ticket, requested)}


def difference(state, body):
    record(body, ("load", "from_revision", "to_revision"))
    name = body["load"]
    start = revision(state, {"load": name, "revision": body["from_revision"]})
    end = revision(state, {"load": name, "revision": body["to_revision"]})
    if start["revision"] > end["revision"]:
        raise Fault("revision-order")
    return {"load": name, "from_revision": start["revision"], "to_revision": end["revision"],
            **delta(start, end)}
