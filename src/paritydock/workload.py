"""Reproducible standard-lane handovers and sealed report consistency checks."""
from itertools import islice
from random import Random
from statistics import quantiles
from time import perf_counter
import tracemalloc

from .api import invoke
from .common import Fault
from .storage import Dock


def scene(count):
    return [dict(id=f"tile-{i:05d}", bank=f"gpu-{i % 3}", tick=i // 3,
                 payload=(i % 65536).to_bytes(2, "little").hex()) for i in range(count)]


def load(dock, rows, parts=None):
    def call(action, **body):
        return invoke(dock, action, body)
    run = "shadow"
    call("open", run=run, start=0, stop=1 + max(row["tick"] for row in rows))
    for index, part in enumerate([rows] if parts is None else parts):
        call("slots", run=run, part=f"part-{index}", rows=part)
    samples = [{key: row[key] for key in ("id", "bank", "tick")} for row in rows
               if int(row["id"].split("-")[1]) % 7 == 0]
    call("capture-marks", run=run, rows=samples)
    call("seal", run=run)
    return call("diagnose", run=run)


def demo():
    dock = Dock(":memory:")
    try:
        diagnosis = load(dock, scene(6))
        ticket = invoke(dock, "book", dict(run="shadow", ticket="routine", limit_bps=5000))
        invoke(dock, "stage", dict(load="rack", ticket="routine"))
        receipt = invoke(dock, "dispatch", dict(load="rack", expected=1, dispatch="receipt"))
        delivery = invoke(dock, "fetch", dict(dispatch="receipt"))
        return {"report": diagnosis["dashboard"], "risk": ticket["risk"],
                "receipt": receipt, "delivery": delivery}
    finally:
        dock.close()


def benchmark(count, runs):
    if not 1 <= count <= 50_000 or not 2 <= runs <= 20:
        raise Fault("bench-range")
    rows = scene(count)
    durations = []
    peak = 0
    for _ in range(runs):
        dock = Dock(":memory:")
        try:
            tracemalloc.start()
            started = perf_counter()
            load(dock, rows)
            durations.append(perf_counter() - started)
            peak = max(peak, tracemalloc.get_traced_memory()[1])
        finally:
            tracemalloc.stop()
            dock.close()
    p95 = min(max(durations), quantiles(durations, n=20, method="inclusive")[-1])
    return {"tensors": count, "runs": runs, "p95_ms": round(p95 * 1000, 3),
            "tensors_per_second": round(count * runs / sum(durations)), "peak_bytes": peak}


def replay(seed, rounds):
    if not 1 <= rounds <= 10_000:
        raise Fault("fuzz-range")
    generator = Random(seed)
    for attempt in range(rounds):
        rows = scene(generator.randint(3, 35))
        shuffled = rows.copy()
        generator.shuffle(shuffled)
        shuffled.extend(shuffled[:3])
        iterator = iter(shuffled)
        parts = []
        while part := list(islice(iterator, generator.randint(1, 8))):
            parts.append(part)
        first, second = Dock(":memory:"), Dock(":memory:")
        try:
            if load(first, rows) != load(second, rows, parts):
                return dict(seed=seed, rounds=rounds, mismatch=attempt)
        finally:
            first.close()
            second.close()
    return dict(seed=seed, rounds=rounds, mismatch=None)
