"""Persist independent hardware evidence without counting duplicate pulses."""
from ..common import Fault, integer, record
from ..roster.contracts import shutter, writable
from .contracts import busy, mark, scan, submission
from .windows import ClockMap, attest, coverage, first_overlap, merge_batch, partition_spans, scan_raw


def _collect(state, body, source, parser):
    run, rows = submission(body)
    shadow = shutter(state, run)
    original = shadow[source]
    combined = merge_batch(original, rows, parser, shadow["layout"])
    accepted = len(combined) - len(original)
    if accepted:
        writable(shadow)
        if source == "marks":
            attest(combined, shadow["slots"])
        shadow[source] = combined
    return {"run": run, "source": source, "accepted": accepted, "total": len(combined)}


def capture_busy(state, body):
    return _collect(state, body, "busy", busy)


def capture_marks(state, body):
    return _collect(state, body, "marks", mark)


def read_busy(state, body):
    run, bank = scan(body)
    shadow = shutter(state, run)
    clock = ClockMap(shadow["busy"].values())
    names = [bank] if bank else sorted(clock.banks)
    return {"run": run, "banks": {name: clock.banks.get(name, []) for name in names},
            "ticks": {name: clock.duration(name) for name in names},
            "clock_stop": shadow["layout"]["stop"],
            "coverage": {key: value for key, value in coverage(clock, shadow["layout"]["start"],
                                                             shadow["layout"]["stop"]).items() if key in names}}


def pulses(state, body):
    run, bank = scan(body)
    shadow = shutter(state, run)
    matches = (row for row in shadow["marks"].values() if bank is None or row["bank"] == bank)
    rows = sorted(matches, key=lambda row: (row["tick"], row["bank"], row["id"]))
    return {"run": run, "rows": rows, "count": len(rows)}


def read_tick(state, body):
    run, bank = scan({key: value for key, value in body.items() if key != "tick"})
    if bank is None:
        raise Fault("bank-required")
    tick = integer(body.get("tick"), "tick")
    shadow = shutter(state, run)
    clock = ClockMap(shadow["busy"].values())
    if not shadow["layout"]["start"] <= tick < shadow["layout"]["stop"]:
        raise Fault("clock-outside-run", tick=tick)
    span = clock.find(bank, tick)
    return {"run": run, "bank": bank, "tick": tick, "busy_span": list(span) if span else None}


def clock_window(state, body):
    record(body, ("run", "bank", "start", "stop"))
    run, bank = scan({"run": body["run"], "bank": body["bank"]})
    shadow = shutter(state, run)
    layout = shadow["layout"]
    start = integer(body["start"], "start", layout["start"], layout["stop"] - 1)
    stop = integer(body["stop"], "stop", start + 1, layout["stop"])
    clock = ClockMap(shadow["busy"].values())
    spans = partition_spans(clock, bank, start, stop)
    count = sum(span["stop"] - span["start"] for span in spans if span["state"] == "busy")
    return {"run": run, "bank": bank, "start": start, "stop": stop,
            "spans": spans, "busy_ticks": count, "first_busy": first_overlap(clock, bank, start, stop)}


def recorder_log(state, body):
    run, bank = scan(body)
    shadow = shutter(state, run)
    return {"run": run, "bank": bank, "rows": scan_raw(shadow, bank)}
