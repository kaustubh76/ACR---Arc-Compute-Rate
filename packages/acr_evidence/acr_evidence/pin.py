"""The environment a bit-exact recompute needs, set before numpy loads.

The estimator runs two LAPACK paths (an SVD behind the hedonic WLS and a solve
in the RTS smoother). Multithreaded BLAS blocks those differently per thread
count, which moves the low bits, and a WAD integer exposes every bit of a
float64. So the producer and every verifier run single-threaded.

``VECLIB_MAXIMUM_THREADS`` is here because this machine's numpy links Apple
Accelerate, which ignores the OpenBLAS/OMP variables the test suite pins.
``PYTHONHASHSEED`` is belt-and-braces: probe P1 measured identical output under
a different seed, but a fixed seed removes the question.
"""

from __future__ import annotations

import os
import sys

PINS: dict[str, str] = {
    "OPENBLAS_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
    "VECLIB_MAXIMUM_THREADS": "1",
    "PYTHONHASHSEED": "0",
}


def missing() -> list[str]:
    return [k for k, v in PINS.items() if os.environ.get(k) != v]


def pinned_env(base: dict | None = None) -> dict[str, str]:
    env = dict(os.environ if base is None else base)
    env.update(PINS)
    return env


def reexec_pinned() -> None:
    """Re-exec this interpreter with the pins when any is missing.

    Must run before numpy is imported: thread counts and the hash seed are read
    once, at load. A no-op when already pinned, so it is safe to call first
    thing in every entry point.
    """
    if not missing():
        return
    if "numpy" in sys.modules:  # too late to fix in-process; re-exec is the only way
        pass
    os.execve(sys.executable, [sys.executable, *sys.argv], pinned_env())


def assert_pinned() -> None:
    m = missing()
    if m:
        raise RuntimeError(f"recompute environment not pinned: {', '.join(m)}")
