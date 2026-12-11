"""Estimate and book material against the sealed report before handover."""
from ..bounds import service as diagnostics
from ..common import Fault, array, record, token
from .contracts import allocation, candidate_scope, evidence_query, index_query, key, public, request, stored
from .limits import contrast, label, margin, masks, outline, review_identity, schedule, verdicts, verify_ticket


def review(state, details):
    report = diagnostics.report(state, candidate_scope(details))
    return {**outline(report, details), "request": details, "route": allocation(details)}


def assess(state, body):
    return public(review(state, request(body)))


def book(state, body):
    details = request(body)
    name = details["ticket"]
    previous = state["tickets"].get(name)
    if previous is not None:
        if previous["request"] != details:
            raise Fault("ticket-conflict", ticket=name)
        return public(previous)
    ticket = review(state, details)
    if not ticket["risk"]["eligible"]:
        raise Fault("risk-limit", risk=ticket["risk"], ticket=name)
    ticket["stamp"] = label(ticket)
    state["tickets"][name] = verify_ticket(ticket)
    return public(ticket)


def read_ticket(state, body):
    return public(verify_ticket(stored(state, key(body))))


def compare_banks(state, body):
    record(body, ("ticket", "run", "limit_bps"))
    details = request(body)
    candidate = review(state, details)
    return {"run": token(body["run"], "run"), **contrast(candidate)}


def booked(state, body):
    run, bank = index_query(body)
    return {"run": run, "bank": bank, "tickets": schedule(state, run, bank)}


def support(state, body):
    name, member = evidence_query(body)
    return review_identity(stored(state, name), member)


def headroom(state, body):
    name = key(body)
    planned = stored(state, name)
    return {"ticket": name, "stamp": planned["stamp"], **margin(planned["risk"])}


def booked_partitions(state, body):
    name = key(body)
    ticket = verify_ticket(stored(state, name))
    return {"ticket": name, "seal": ticket["seal"], "banks": masks(ticket)}


def evidence_set(state, body):
    record(body, ("ticket", "ids"))
    name = token(body["ticket"], "ticket")
    names = [token(item, "id") for item in array(body["ids"], "ids")]
    ticket = verify_ticket(stored(state, name))
    return {"ticket": name, "seal": ticket["seal"], "verdicts": verdicts(ticket, names)}
