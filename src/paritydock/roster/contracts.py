"""Independent expected tensor identities and their payloads."""
import re

from ..common import Fault, integer, record, token


def configuration(body):
    record(body, ("run", "start", "stop"))
    start = integer(body["start"], "start")
    stop = integer(body["stop"], "stop")
    if stop <= start:
        raise Fault("empty-clock-window")
    return dict(run=token(body["run"], "run"), start=start, stop=stop)


def slot(item, layout):
    record(item, ("id", "bank", "tick", "payload"))
    name = token(item["id"], "id")
    bank = token(item["bank"], "bank")
    tick = integer(item["tick"], "tick", layout["start"], layout["stop"] - 1)
    payload = item["payload"]
    if (not isinstance(payload, str) or not 0 < len(payload) <= 8192
            or len(payload) % 2 or re.fullmatch(r"[0-9a-fA-F]+", payload) is None):
        raise Fault("bad-payload", id=name)
    return dict(id=name, bank=bank, tick=tick, payload=payload.lower())


def reference(body):
    record(body, ("run",))
    return token(body["run"], "run")


def shutter(state, run):
    try:
        return state["runs"][run]
    except KeyError:
        raise Fault("run-missing", run=run) from None


def writable(shadow):
    if shadow["seal"] is not None:
        raise Fault("run-sealed", run=shadow["layout"]["run"])
    return shadow


def frozen(shadow):
    if shadow["seal"] is None:
        raise Fault("run-unsealed", run=shadow["layout"]["run"])
    return shadow
