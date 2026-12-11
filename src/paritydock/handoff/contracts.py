"""Atomic transfer intents and receipts for offline tensor workers."""
from ..common import Fault, array, integer, record, token


def dispatch_args(body):
    record(body, ("load", "expected", "dispatch"))
    return (token(body["load"], "load"), integer(body["expected"], "expected", low=1),
            token(body["dispatch"], "dispatch"))


def receipt_args(body):
    record(body, ("dispatch",))
    return token(body["dispatch"], "dispatch")


def get_receipt(state, dispatch):
    previous = state["dispatches"].get(dispatch)
    if previous is None:
        raise Fault("dispatch-missing", dispatch=dispatch)
    return previous


def route_args(body):
    record(body, (), ("bank",))
    return "joint" if "bank" not in body else "bank:" + token(body["bank"], "bank")


def route_bank(route):
    return route.removeprefix("bank:") if route.startswith("bank:") else None


def delivery_filter(body):
    record(body, ("run",), ("bank",))
    predicate = {"bank": body["bank"]} if "bank" in body else {}
    return token(body["run"], "run"), route_args(predicate) if predicate else None


def retry(previous, name, revision, request):
    if name != previous["load"] or revision != previous["revision"]:
        raise Fault("dispatch-conflict", dispatch=request)
    return previous


def index_args(body):
    record(body, ("run", "ids"))
    names = [token(value, "id") for value in array(body["ids"], "ids")]
    if len(set(names)) != len(names):
        raise Fault("duplicate-index-query")
    return token(body["run"], "run"), names
