"""Roster merging, physical identity lookup and immutable capture stamps."""
from ..common import Fault, array, stamp
from .contracts import slot


def frame(layout):
    return {"layout": layout, "parts": {}, "slots": {}, "marks": {},
            "busy": {}, "seal": None}


def prepare(rows, layout):
    sorted_slots = {}
    for raw in array(rows, "rows"):
        observed = slot(raw, layout)
        name = observed["id"]
        if name in sorted_slots and sorted_slots[name] != observed:
            raise Fault("two-roster-values", id=name)
        sorted_slots[name] = observed
    return dict(sorted(sorted_slots.items()))


def position_table(rows):
    locations = {}
    for name, row in rows.items():
        place = (row["bank"], row["tick"])
        if place in locations and name != locations[place]:
            raise Fault("roster-cell-occupied", bank=place[0], tick=place[1])
        locations[place] = name
    return locations


def merge(shadow, incoming):
    old = shadow["slots"]
    for name in old.keys() & incoming.keys():
        if old[name] != incoming[name]:
            raise Fault("roster-identity-conflict", id=name)
    combined = old | incoming
    position_table(combined)
    return combined


def fingerprint(shadow):
    core = {key: shadow[key] for key in ("layout", "slots", "marks", "busy")}
    return stamp(core)


def inventory(shadow, bank):
    per_bank = {}
    output = []
    for row in shadow["slots"].values():
        lane = row["bank"]
        per_bank[lane] = per_bank.get(lane, 0) + 1
        if bank is None or lane == bank:
            output.append(row)
    output.sort(key=lambda row: (row["bank"], row["tick"], row["id"]))
    return {"layout": shadow["layout"], "banks": dict(sorted(per_bank.items())),
            "seal": shadow["seal"], "rows": output}


def verified_layout(shadow):
    layout = shadow["layout"]
    rows = shadow["slots"]
    covered = position_table(rows)
    if len(covered) != len(rows):
        raise Fault("inconsistent-roster")
    for name, row in rows.items():
        if name != row["id"]:
            raise Fault("roster-key-mismatch", id=name)
        if not layout["start"] <= row["tick"] < layout["stop"]:
            raise Fault("roster-clock-mismatch", id=name)
    return layout


def bank_profile(shadow):
    profile = {}
    for row in shadow["slots"].values():
        bank = row["bank"]
        if bank not in profile:
            profile[bank] = {"first": row["tick"], "last": row["tick"], "count": 0, "bytes": 0}
        column = profile[bank]
        column["first"] = min(column["first"], row["tick"])
        column["last"] = max(column["last"], row["tick"])
        column["count"] += 1
        column["bytes"] += len(row["payload"]) // 2
    return dict(sorted(profile.items()))
