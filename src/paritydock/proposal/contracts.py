"""Work orders select one combined run or a single bank, with an inclusive risk limit."""
from ..common import Fault, integer, record, token


def request(body):
    record(body, ("ticket", "run", "limit_bps"), ("bank",))
    return {"ticket": token(body["ticket"], "ticket"), "run": token(body["run"], "run"),
            "bank": token(body["bank"], "bank") if "bank" in body else None,
            "limit_bps": integer(body["limit_bps"], "limit_bps", high=10_000)}


def key(body):
    record(body, ("ticket",))
    return token(body["ticket"], "ticket")


def stored(state, name):
    value = state["tickets"].get(name)
    if value is None:
        raise Fault("ticket-missing", ticket=name)
    return value


def allocation(details):
    scope = details["bank"]
    return "joint" if scope is None else f"bank:{scope}"


def public(ticket):
    return {key: value for key, value in ticket.items() if key != "evidence"}


def index_query(body):
    record(body, ("run",), ("bank",))
    run = token(body["run"], "run")
    bank = token(body["bank"], "bank") if "bank" in body else None
    return run, bank


def candidate_scope(details):
    bank = details["bank"]
    return {"run": details["run"], **({"bank": bank} if bank is not None else {})}


def evidence_query(body):
    record(body, ("ticket", "id"))
    return token(body["ticket"], "ticket"), token(body["id"], "id")
