"""A readable diagnosis of which sealed tensor was seen by the parity hardware."""
from ..common import Fault, integer, record, token
from ..roster.contracts import frozen, shutter
from .census import by_ticks, evidence_counts, examples_by_bank, group, inspect_pair, legacy_dashboard, readings, tick_matrix, totals
from .contracts import query, validate_findings


def report(state, body):
    run, bank = query(body)
    shadow = frozen(shutter(state, run))
    rows = [item.as_record() for item in readings(shadow) if bank is None or item.bank == bank]
    return {"run": run, "seal": shadow["seal"], "scope": bank, "rows": validate_findings(rows),
            "totals": totals(rows), "banks": group(rows), "dashboard": legacy_dashboard(shadow, rows)}


def focus(state, body):
    record(body, ("run", "id"))
    name = token(body["id"], "id")
    outcome = report(state, {"run": body["run"]})
    for row in outcome["rows"]:
        if row["id"] == name:
            return {"run": outcome["run"], "seal": outcome["seal"], "finding": row}
    raise Fault("finding-missing", id=name)


def clock_slice(state, body):
    record(body, ("run", "start", "stop"), ("bank",))
    start = integer(body["start"], "start")
    stop = integer(body["stop"], "stop")
    if stop <= start:
        raise Fault("empty-clock-window")
    attrs = {key: body[key] for key in body if key in {"run", "bank"}}
    outcome = report(state, attrs)
    rows = by_ticks(outcome["rows"], start, stop)
    return {"run": outcome["run"], "seal": outcome["seal"], "scope": outcome["scope"],
            "start": start, "stop": stop, "rows": rows, "totals": totals(rows)}


def evidence(state, body):
    outcome = report(state, body)
    return {"run": outcome["run"], "seal": outcome["seal"], "scope": outcome["scope"],
            "identities": evidence_counts(outcome["rows"]), "clock": tick_matrix(outcome["rows"]),
            "examples": examples_by_bank(outcome["rows"])}


def juxtapose(state, body):
    record(body, ("left", "right"), ("bank",))
    scope = {"bank": body["bank"]} if "bank" in body else {}
    left = report(state, dict(run=body["left"], **scope))
    right = report(state, dict(run=body["right"], **scope))
    return {"left": {key: left[key] for key in ("run", "seal", "totals", "dashboard")},
            "right": {key: right[key] for key in ("run", "seal", "totals", "dashboard")},
            "same_dashboard": left["dashboard"] == right["dashboard"],
            "changed_findings": inspect_pair(left, right)}
