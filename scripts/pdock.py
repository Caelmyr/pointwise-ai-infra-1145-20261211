#!/usr/bin/env python3
"""Isolated entry point: keeps ``python -I`` semantics while finding paritydock.

The checked-in JSON captures are untrusted input, so rehearsals run with
``python3 -I`` (no cwd / PYTHONPATH injection such as a planted json.py).
This wrapper lives outside the data directories and only adds the package
source tree to ``sys.path``.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from paritydock.__main__ import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
