"""``python -m acr_evidence.selfcheck BUNDLE [IID ...]`` — exit 0 iff every
named print re-derives EXACTLY from the bundle, in this fresh process.

The worker runs this before uploading anything, so a bundle that our own
verifier would fail never reaches Walrus or the ledger. Being a separate
process is the point: nothing is shared with the producer but the bytes.
"""

from __future__ import annotations

import json
import sys


def main(argv: list[str]) -> int:
    from .pin import reexec_pinned

    reexec_pinned()
    from pathlib import Path

    from .bundle import parse_bundle
    from .recompute import compare, recompute_all

    b = parse_bundle(Path(argv[0]).read_bytes())
    ids = argv[1:] or sorted(b["prints"])
    diffs = {iid: compare(b, iid, p, d) for iid, (p, d) in recompute_all(b, ids).items()}
    bad = {k: v for k, v in diffs.items() if v}
    print(json.dumps({"exact": not bad, "checked": ids, "diff": bad}, default=str))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
