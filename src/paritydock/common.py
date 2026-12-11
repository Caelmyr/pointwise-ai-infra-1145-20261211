"""Shared wire values and error framing."""
import hashlib
import json
import re


class Fault(ValueError):
    def __init__(self, code, **details):
        super().__init__(code)
        self.code = code
        self.details = details

    def response(self):
        return {"error": self.code, **self.details}


def encoding(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def stamp(value):
    return hashlib.sha256(encoding(value)).hexdigest()


def token(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value):
        raise Fault("bad-token", field=field)
    return value


def integer(value, field, low=0, high=2**53-1):
    if type(value) is not int or not low <= value <= high:
        raise Fault("bad-integer", field=field)
    return value


def record(value, required, optional=()):
    if not isinstance(value, dict):
        raise Fault("expected-object")
    missing = sorted(set(required) - value.keys())
    unknown = sorted(value.keys() - set(required) - set(optional))
    if missing or unknown:
        raise Fault("bad-fields", missing=missing, unknown=unknown)
    return value


def array(value, field, limit=50_000):
    if not isinstance(value, list) or len(value) > limit:
        raise Fault("bad-array", field=field, limit=limit)
    return value


def identical(previous, current, code):
    if previous != current:
        raise Fault(code)
    return previous
