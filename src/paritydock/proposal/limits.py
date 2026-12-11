"""Statistical limit enforcement and risk evidence binding for booked work."""
from ..common import Fault, stamp


def grade(evidence, members, limit):
    counts = {"fault": 0, "unknown": 0, "clear": 0}
    if len(members) != len(set(members)):
        raise Fault("duplicate-risk-member")
    for member in members:
        if member not in evidence:
            raise Fault("risk-source-missing", id=member)
        counts[evidence[member]] += 1
    upper_count = counts["fault"] + counts["unknown"]
    qualifies = bool(members) and upper_count * 10_000 <= len(members) * limit
    return {"counts": counts, "upper_count": upper_count, "tensors": len(members),
            "limit_bps": limit, "eligible": qualifies}


def partition(report):
    grouped = {}
    for row in report["rows"]:
        grouped.setdefault(row["bank"], []).append(row["id"])
    return {bank: sorted(names) for bank, names in sorted(grouped.items())}


def outline(report, request):
    evidence = {row["id"]: row["state"] for row in report["rows"]}
    groups = partition(report)
    members = sorted(evidence)
    risk = grade(evidence, members, request["limit_bps"])
    return {"seal": report["seal"], "groups": groups, "members": members,
            "risk": risk, "evidence": evidence}


def label(ticket):
    keys = ("request", "seal", "members", "risk")
    return stamp({key: ticket[key] for key in keys})


def schedule(state, run, bank):
    tickets = []
    for name, ticket in sorted(state["tickets"].items()):
        request = ticket["request"]
        if request["run"] != run or (bank is not None and request["bank"] != bank):
            continue
        tickets.append({"ticket": name, "route": ticket["route"], "seal": ticket["seal"],
                        "load": state["racks"].get(name), "members": len(ticket["members"]),
                        "limit_bps": request["limit_bps"], "stamp": ticket["stamp"]})
    return tickets


def margin(risk):
    capacity = risk["tensors"] * risk["limit_bps"] // 10_000
    return {"allowed": capacity, "upper_count": risk["upper_count"],
            "headroom": capacity - risk["upper_count"]}


def review_identity(ticket, name):
    if name not in ticket["evidence"]:
        raise Fault("ticket-member-missing", id=name)
    source = ticket["evidence"][name]
    bank = next((bank for bank, members in ticket["groups"].items() if name in members), None)
    if bank is None:
        raise Fault("ticket-group-missing", id=name)
    return {"ticket": ticket["request"]["ticket"], "id": name, "bank": bank,
            "state": source, "seal": ticket["seal"], "stamp": ticket["stamp"]}


def verify_ticket(ticket):
    members = ticket["members"]
    flattened = [name for names in ticket["groups"].values() for name in names]
    if members != sorted(flattened) or set(members) != ticket["evidence"].keys():
        raise Fault("ticket-evidence-mismatch")
    if ticket["risk"] != grade(ticket["evidence"], members, ticket["request"]["limit_bps"]):
        raise Fault("ticket-census-mismatch")
    if ticket.get("stamp") != label(ticket):
        raise Fault("ticket-stamp-mismatch")
    return ticket


def contrast(candidate):
    evidence = candidate["evidence"]
    ceiling = candidate["request"]["limit_bps"]
    partitions = candidate["groups"]
    groups = {bank: grade(evidence, members, ceiling) for bank, members in partitions.items()}
    clearable, held = [], []
    for bank, risk in groups.items():
        bucket = clearable if risk["eligible"] else held
        bucket.append(bank)
    return {"joint": candidate["risk"], "banks": groups,
            "banks_eligible": clearable, "banks_held": held}


def masks(ticket):
    result = {}
    for bank, members in ticket["groups"].items():
        risk = grade(ticket["evidence"], members, ticket["request"]["limit_bps"])
        result[bank] = {"risk": risk, "headroom": margin(risk),
                        "uncertain": [name for name in members if ticket["evidence"][name] == "unknown"]}
    return result


def verdicts(ticket, names):
    verdict = {}
    for name in sorted(names):
        if name in ticket["evidence"]:
            item = review_identity(ticket, name)
            verdict[name] = {"state": item["state"], "bank": item["bank"]}
    return verdict
