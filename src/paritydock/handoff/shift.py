"""Duty handover: choose a compliant delivery commitment and execute it."""
from ..common import Fault, stamp
from ..bounds.census import readings
from ..manifest.contracts import check_version, current
from ..manifest.service import stage
from ..proposal.contracts import stored
from ..proposal.limits import grade
from ..proposal.service import book
from ..roster.contracts import frozen, shutter
from .packing import prepare, prevent_reuse, summary, transfer
from .shift_contracts import shift_args


def _bank_groups(shadow):
    groups = {}
    for item in readings(shadow):
        groups.setdefault(item.bank, []).append(item.tensor)
    return {bank: sorted(names) for bank, names in sorted(groups.items())}


def _bank_risks(shadow, limit):
    evidence = {item.tensor: item.state for item in readings(shadow)}
    return {bank: grade(evidence, members, limit) for bank, members in _bank_groups(shadow).items()}


def _joint_risk(shadow, limit):
    groups = _bank_groups(shadow)
    members = sorted(name for names in groups.values() for name in names)
    if not members:
        return None
    evidence = {item.tensor: item.state for item in readings(shadow)}
    return grade(evidence, members, limit)


def _dispatch_load(state, load_name, revision, dispatch_name):
    load = current(state, load_name)
    check_version(load, revision)
    ticket = stored(state, load["ticket"])
    pack = prepare(state, load, ticket, dispatch_name)
    prevent_reuse(state, pack)
    transfer(state, load, pack)
    return summary(pack)


def _book_stage_dispatch(state, run, limit, bank, dispatch_name):
    suffix = "joint" if bank is None else f"bank-{bank}"
    ticket_name = f"{dispatch_name}-{suffix}-ticket"
    load_name = f"{dispatch_name}-{suffix}-rack"
    request = {"run": run, "ticket": ticket_name, "limit_bps": limit}
    if bank is not None:
        request["bank"] = bank
    book(state, request)
    stage(state, {"load": load_name, "ticket": ticket_name})
    return _dispatch_load(state, load_name, 1, dispatch_name)


def _plan(shadow, limit, policy):
    groups = _bank_groups(shadow)
    risks = _bank_risks(shadow, limit)
    joint_risk = _joint_risk(shadow, limit)
    eligible_banks = sorted(bank for bank, risk in risks.items() if risk["eligible"])
    held_banks = sorted(bank for bank, risk in risks.items() if not risk["eligible"])
    if policy == "joint":
        chosen = {"policy": "joint", "eligible": bool(joint_risk and joint_risk["eligible"]),
                  "risk": joint_risk, "eligible_banks": eligible_banks, "held_banks": held_banks,
                  "groups": groups}
    else:
        chosen = {"policy": "split", "eligible": bool(eligible_banks),
                  "risk": {bank: risks[bank] for bank in eligible_banks},
                  "eligible_banks": eligible_banks, "held_banks": held_banks, "groups": groups}
    alternative = {"policy": "joint" if policy == "split" else "split",
                   "eligible": bool(joint_risk and joint_risk["eligible"]),
                   "risk": joint_risk, "eligible_banks": eligible_banks, "held_banks": held_banks}
    return chosen, alternative


def shift(state, body):
    run, limit, dispatch, policy = shift_args(body)
    shadow = frozen(shutter(state, run))
    journal = state.setdefault("shifts", {})
    intent = {"run": run, "limit_bps": limit, "dispatch": dispatch, "policy": policy}
    signature = stamp(intent)
    previous = journal.get(dispatch)
    if previous is not None:
        if previous["intent"] != signature:
            raise Fault("shift-conflict", dispatch=dispatch)
        return previous["result"]
    chosen, alternative = _plan(shadow, limit, policy)
    result = {"run": run, "limit_bps": limit, "dispatch": dispatch, "policy": policy,
              "delivered": [], "held": [], "alternative": alternative}
    if policy == "joint":
        if chosen["eligible"]:
            result["delivered"].append(_book_stage_dispatch(state, run, limit, None, dispatch))
        else:
            # No qualified material: leave everything for verification, write nothing.
            result["held"] = [{"bank": bank, "risk": risks}
                              for bank, risks in _bank_risks(shadow, limit).items()]
    else:
        for bank in chosen["eligible_banks"]:
            result["delivered"].append(
                _book_stage_dispatch(state, run, limit, bank, f"{dispatch}-{bank}"))
        result["held"] = [{"bank": bank, "risk": _bank_risks(shadow, limit)[bank]}
                          for bank in chosen["held_banks"]]
    journal[dispatch] = {"intent": signature, "result": result}
    return result
