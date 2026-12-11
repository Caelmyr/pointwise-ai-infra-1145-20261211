"""Bank-local write-busy geometry and parity-pulse validation."""
from bisect import bisect_right
from collections import defaultdict

from ..common import Fault


def merge_batch(previous, raw_rows, parse, layout):
    current = previous.copy()
    for raw in raw_rows:
        row = parse(raw, layout)
        original = current.setdefault(row["id"], row)
        if original != row:
            raise Fault("recorder-identity-conflict", id=row["id"])
    return current


def attest(marks, slots):
    for name in sorted(marks):
        source = slots.get(name)
        if source is None:
            raise Fault("pulse-without-slot", id=name)
        pulse = marks[name]
        if (source["bank"], source["tick"]) != (pulse["bank"], pulse["tick"]):
            raise Fault("pulse-slot-mismatch", id=name)


def consolidated(rows):
    spans = defaultdict(list)
    for row in rows:
        spans[row["bank"]].append((row["start"], row["stop"]))
    output = {}
    for bank, intervals in sorted(spans.items()):
        merged = []
        for start, stop in sorted(intervals):
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], stop)
            else:
                merged.append([start, stop])
        output[bank] = merged
    return output


class ClockMap:
    """Lookup against a normalized snapshot without enumerating integer ticks."""

    def __init__(self, rows):
        self.banks = consolidated(rows)
        self.starts = {bank: tuple(start for start, _ in spans)
                       for bank, spans in self.banks.items()}

    def find(self, bank, tick):
        position = bisect_right(self.starts.get(bank, ()), tick) - 1
        if position < 0:
            return None
        start, stop = self.banks[bank][position]
        return (start, stop) if tick < stop else None

    def duration(self, bank):
        return sum(right - left for left, right in self.banks.get(bank, ()))


def partition_spans(clock, bank, start, stop):
    """Return maximal busy/live spans clipped to one hardware clock window."""
    clipped = []
    cursor = start
    for old_left, old_right in clock.banks.get(bank, ()):
        if old_right <= start:
            continue
        if old_left >= stop:
            break
        left, right = max(start, old_left), min(stop, old_right)
        if cursor < left:
            clipped.append({"state": "live", "start": cursor, "stop": left})
        clipped.append({"state": "busy", "start": left, "stop": right})
        cursor = right
    if cursor < stop:
        clipped.append({"state": "live", "start": cursor, "stop": stop})
    return clipped


def scan_raw(shadow, bank):
    return sorted((row for row in shadow["busy"].values() if bank is None or row["bank"] == bank),
                  key=lambda row: (row["bank"], row["start"], row["stop"], row["id"]))


def coverage(clock, start, stop):
    by_bank = {}
    for bank in clock.banks:
        intervals = partition_spans(clock, bank, start, stop)
        busy = sum(x["stop"] - x["start"] for x in intervals if x["state"] == "busy")
        by_bank[bank] = {"busy_ticks": busy, "live_ticks": stop - start - busy}
    return by_bank


def first_overlap(clock, bank, start, stop):
    for window in partition_spans(clock, bank, start, stop):
        if window["state"] == "busy":
            return {"start": window["start"], "stop": window["stop"]}
    return None
