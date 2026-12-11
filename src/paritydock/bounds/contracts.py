"""Value objects for recorder evidence and explicit array summaries."""
from dataclasses import dataclass
from fractions import Fraction

from ..common import Fault, record, token


@dataclass(frozen=True, slots=True)
class Finding:
    tensor: str
    bank: str
    tick: int
    state: str
    interval: tuple[int, int] | None = None

    def as_record(self):
        return dict(id=self.tensor, bank=self.bank, tick=self.tick, state=self.state,
                    busy_span=list(self.interval) if self.interval else None)


@dataclass(frozen=True, slots=True)
class Census:
    tensors: int
    parity_errors: int
    uncertain: int = 0

    def __post_init__(self):
        if min(self.tensors, self.parity_errors, self.uncertain) < 0:
            raise ValueError("negative census count")
        if self.parity_errors + self.uncertain > self.tensors:
            raise ValueError("unsupported census count")

    def presentation(self):
        def ratio(count):
            if not self.tensors:
                return None
            reduced = Fraction(count, self.tensors)
            return [reduced.numerator, reduced.denominator]
        upper = self.parity_errors + self.uncertain
        return dict(tensors=self.tensors, parity_errors=self.parity_errors,
                    uncertain=self.uncertain, lower=ratio(self.parity_errors), upper=ratio(upper))


def query(body):
    record(body, ("run",), ("bank",))
    return token(body["run"], "run"), token(body["bank"], "bank") if "bank" in body else None


def supported(state):
    if state not in {"fault", "clear", "unknown"}:
        raise Fault("bad-evidence-state", state=state)
    return state


def validate_findings(rows):
    names = set()
    for item in rows:
        name = item["id"]
        if name in names:
            raise Fault("finding-identity-repeated", id=name)
        names.add(name)
        state = supported(item["state"])
        interval = item["busy_span"]
        if interval is not None:
            left, right = interval
            if not left <= item["tick"] < right:
                raise Fault("finding-wrong-interval", id=name)
        elif state == "unknown":
            raise Fault("finding-span-required", id=name)
    return rows
