"""Worker pulls name their channel and prove they got an intact tensor package."""
from ..common import Fault, integer, record, token
from ..handoff.contracts import route_args


def fetch_args(body):
    record(body, ("dispatch",), ("bank",))
    scope = {"bank": body["bank"]} if "bank" in body else {}
    return token(body["dispatch"], "dispatch"), route_args(scope)


def confirm_args(body):
    record(body, ("dispatch", "digest", "worker"), ("bank",))
    dispatch, route = fetch_args({key: value for key, value in body.items() if key in {"dispatch", "bank"}})
    worker = token(body["worker"], "worker")
    digest = body["digest"]
    if (not isinstance(digest, str) or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)):
        raise Fault("bad-digest")
    return dispatch, route, worker, digest


def trace_args(body):
    record(body, ("dispatch", "id"), ("bank",))
    dispatch, route = fetch_args({key: value for key, value in body.items() if key != "id"})
    return dispatch, route, token(body["id"], "id")


def segment_args(body):
    record(body, ("dispatch", "offset", "count"), ("bank",))
    dispatch, route = fetch_args({key: value for key, value in body.items() if key in {"dispatch", "bank"}})
    offset = integer(body["offset"], "offset")
    count = integer(body["count"], "count", low=1, high=1024)
    return dispatch, route, offset, count


def worker_scope(body):
    record(body, ("worker",), ("bank",))
    route = route_args({"bank": body["bank"]} if "bank" in body else {})
    return token(body["worker"], "worker"), route
