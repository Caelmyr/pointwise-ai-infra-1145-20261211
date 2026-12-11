"""Legacy pulse-only diagnostics for a sealed inventory."""
from collections import defaultdict

from ..recorder.windows import ClockMap
from .contracts import Census, Finding, supported


def readings(shadow):
    """Only roster positions are readings; a busy tick without a tensor is not one."""
    clock = ClockMap(shadow["busy"].values())
    for row in sorted(shadow["slots"].values(), key=lambda item: item["id"]):
        span = clock.find(row["bank"], row["tick"])
        if row["id"] in shadow["marks"]:
            # A real pulse establishes a fault even while the ready lead is busy.
            state = "fault"
        elif span is not None:
            # A missing pulse inside a write-busy interval cannot prove success.
            state = "unknown"
        else:
            state = "clear"
        yield Finding(row["id"], row["bank"], row["tick"], state, span)


def totals(rows):
    count = fault = unknown = 0
    for item in rows:
        evidence = supported(item["state"])
        count += 1
        fault += evidence == "fault"
        unknown += evidence == "unknown"
    return Census(count, fault, unknown).presentation()


def group(rows):
    groups = defaultdict(list)
    for item in rows:
        groups[item["bank"]].append(item)
    return {bank: totals(items) for bank, items in sorted(groups.items())}


def legacy_dashboard(shadow, rows):
    marks = shadow["marks"]
    clock = ClockMap(shadow["busy"].values())
    all_banks = {item["bank"] for item in rows}
    return {"tensors": len(rows), "pulses": sum(row["id"] in marks for row in rows),
            "busy_ticks": {bank: clock.duration(bank) for bank in sorted(all_banks)}}


def by_ticks(rows, from_tick, to_tick):
    """Give only findings that physically occurred in the requested interval."""
    return [item for item in rows if from_tick <= item["tick"] < to_tick]


def tick_matrix(rows):
    """Produce simultaneous bank occupancy without allocating empty clock ticks."""
    ticks = defaultdict(dict)
    for row in rows:
        tick = row["tick"]
        tick_row = ticks[tick]
        bank = row["bank"]
        if bank in tick_row:
            raise ValueError("two findings for one bank and tick")
        tick_row[bank] = {"id": row["id"], "state": row["state"]}
    return [{"tick": tick, "banks": dict(sorted(ticks[tick].items()))} for tick in sorted(ticks)]


def evidence_counts(rows):
    states = {key: [] for key in ("clear", "fault", "unknown")}
    for row in rows:
        states[supported(row["state"])].append(row["id"])
    return {state: sorted(names) for state, names in states.items()}


def inspect_pair(left, right):
    lrows = {item["id"]: item for item in left["rows"]}
    rrows = {item["id"]: item for item in right["rows"]}
    changes = []
    for name in sorted(lrows.keys() & rrows.keys()):
        lvalue = lrows[name]
        rvalue = rrows[name]
        if lvalue["bank"] != rvalue["bank"] or lvalue["tick"] != rvalue["tick"]:
            continue
        if lvalue["state"] != rvalue["state"]:
            changes.append({"id": name, "bank": lvalue["bank"], "tick": lvalue["tick"],
                            "left": lvalue["state"], "right": rvalue["state"]})
    return changes


def examples_by_bank(rows):
    samples = {}
    for row in rows:
        scope = samples.setdefault(row["bank"], {})
        scope.setdefault(row["state"], row["id"])
    return {bank: dict(sorted(states.items())) for bank, states in sorted(samples.items())}
