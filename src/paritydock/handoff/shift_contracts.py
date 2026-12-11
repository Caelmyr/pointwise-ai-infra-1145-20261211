"""Shift handover intents: one stable identity per duty request."""
from ..common import Fault, integer, record, token

POLICIES = ("split", "joint")


def shift_args(body):
    record(body, ("run", "limit_bps", "dispatch"), ("policy",))
    run = token(body["run"], "run")
    limit = integer(body["limit_bps"], "limit_bps", high=10_000)
    dispatch = token(body["dispatch"], "dispatch")
    policy = body.get("policy", "split")
    if policy not in POLICIES:
        raise Fault("bad-policy", policy=policy)
    return run, limit, dispatch, policy
