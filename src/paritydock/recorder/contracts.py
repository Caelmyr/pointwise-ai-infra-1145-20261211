"""Parities and buffer-busy intervals on the capture clock."""
from ..common import Fault, array, integer, record, token


def mark(raw, layout):
    record(raw, ("id", "bank", "tick"))
    return {"id": token(raw["id"], "id"), "bank": token(raw["bank"], "bank"),
            "tick": integer(raw["tick"], "tick", layout["start"], layout["stop"] - 1)}


def busy(raw, layout):
    record(raw, ("id", "bank", "start", "stop"))
    left = integer(raw["start"], "start", layout["start"], layout["stop"] - 1)
    right = integer(raw["stop"], "stop", layout["start"] + 1, layout["stop"])
    if left >= right:
        raise Fault("bad-busy-span", start=left, stop=right)
    return dict(id=token(raw["id"], "id"), bank=token(raw["bank"], "bank"),
                start=left, stop=right)


def submission(body):
    record(body, ("run", "rows"))
    return token(body["run"], "run"), array(body["rows"], "rows")


def scan(body):
    record(body, ("run",), ("bank",))
    bank = token(body["bank"], "bank") if "bank" in body else None
    return token(body["run"], "run"), bank
