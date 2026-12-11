"""Mutable membership while a booked load is still on the staging rack."""
from ..common import Fault, array, integer, record, token


def identity(body):
    record(body, ("load",))
    return token(body["load"], "load")


def draft_order(body):
    record(body, ("load", "ticket"))
    return token(body["load"], "load"), token(body["ticket"], "ticket")


def amendment(body):
    record(body, ("load", "expected", "change", "ids"))
    load = token(body["load"], "load")
    version = integer(body["expected"], "expected", low=1)
    request = token(body["change"], "change")
    items = [token(item, "id") for item in array(body["ids"], "ids")]
    if not items or len(items) != len(set(items)):
        raise Fault("bad-amendment-members")
    return load, version, request, sorted(items)


def current(state, key):
    if key not in state["loads"]:
        raise Fault("load-missing", load=key)
    return state["loads"][key]


def view(load):
    return {key: value for key, value in load.items() if key != "changes"}


def check_version(load, version):
    if load["revision"] != version:
        raise Fault("load-revision", actual=load["revision"], expected=version)
    if load["assignment"] is not None:
        raise Fault("load-dispatched", receipt=load["assignment"])


def version_args(body):
    record(body, ("load", "revision"))
    return token(body["load"], "load"), integer(body["revision"], "revision", low=1)


def rack_scope(body):
    record(body, ("run",), ("bank",))
    run = token(body["run"], "run")
    bank = token(body["bank"], "bank") if "bank" in body else None
    return run, bank


def validate_source(load, ticket):
    if (ticket["request"]["ticket"] != load["ticket"] or ticket["stamp"] != load["stamp"]
            or not set(load["members"]).issubset(ticket["members"])):
        raise Fault("rack-source-mismatch", load=load["load"])
    if set(load["members"]) & set(load["removed"]):
        raise Fault("rack-membership-overlap", load=load["load"])
