"""Build the ground-truth schedule independently of recorder silence."""
from ..common import Fault, record, stamp, token
from .contracts import configuration, reference, shutter, writable
from .slots import bank_profile, fingerprint, frame, inventory, merge, prepare, verified_layout


def open_run(state, body):
    layout = configuration(body)
    name = layout["run"]
    shadow = state["runs"].get(name)
    if shadow is not None:
        if shadow["layout"] != layout:
            raise Fault("run-layout-conflict", run=name)
        return shadow["layout"]
    state["runs"][name] = frame(layout)
    return layout


def load_slots(state, body):
    record(body, ("run", "part", "rows"))
    run = token(body["run"], "run")
    part = token(body["part"], "part")
    shadow = shutter(state, run)
    incoming = prepare(body["rows"], shadow["layout"])
    impression = stamp(incoming)
    previous = shadow["parts"].get(part)
    if previous is not None:
        if previous["stamp"] != impression:
            raise Fault("roster-part-conflict", part=part)
        return previous
    writable(shadow)
    combined = merge(shadow, incoming)
    result = {"run": run, "part": part, "accepted": len(combined) - len(shadow["slots"]),
              "total": len(combined), "stamp": impression}
    shadow["slots"] = combined
    shadow["parts"][part] = result
    return result


def seal(state, body):
    shadow = shutter(state, reference(body))
    if not shadow["slots"]:
        raise Fault("roster-empty")
    if shadow["seal"] is None:
        verified_layout(shadow)
        shadow["seal"] = fingerprint(shadow)
    return {"run": shadow["layout"]["run"], "seal": shadow["seal"],
            "tensors": len(shadow["slots"]), "marks": len(shadow["marks"])}


def roster(state, body):
    record(body, ("run",), ("bank",))
    run = token(body["run"], "run")
    bank = token(body["bank"], "bank") if "bank" in body else None
    return inventory(shutter(state, run), bank)


def profile(state, body):
    run = reference(body)
    shadow = shutter(state, run)
    return {"run": run, "layout": shadow["layout"], "seal": shadow["seal"],
            "banks": bank_profile(shadow), "part_count": len(shadow["parts"])}


def tensor(state, body):
    record(body, ("run", "id"))
    run = token(body["run"], "run")
    name = token(body["id"], "id")
    shadow = shutter(state, run)
    if name not in shadow["slots"]:
        raise Fault("tensor-missing", id=name)
    return {"run": run, "seal": shadow["seal"], "row": shadow["slots"][name]}
