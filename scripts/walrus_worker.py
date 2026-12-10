"""The Walrus worker: drains the evidence spool onto Walrus and the EvidenceLedger.

    uv run python scripts/walrus_worker.py --once
    uv run python scripts/walrus_worker.py --loop          # every 60 s
    uv run python scripts/walrus_worker.py --status
    uv run python scripts/walrus_worker.py --retry-dead print-1765364400

One instance at a time (a lock file in the spool). Keys come from the private
env file only: ACR_EVIDENCE_PRIVATE_KEY (records on Arc) and MORSE_PRIVATE_KEY
(pays Walrus storage through Morse). See acr_evidence/worker.py for the stages.
"""

from __future__ import annotations

import sys
from pathlib import Path

from acr_evidence.pin import reexec_pinned

reexec_pinned()

import argparse  # noqa: E402
import fcntl  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import time  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--loop", action="store_true")
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--retry-dead", metavar="ITEM")
    ap.add_argument("--env-file", default="~/.acr-proof/env")
    ap.add_argument("--spool", default=os.environ.get("ACR_EVIDENCE_SPOOL_DIR", "~/.acr-proof/spool"))
    ap.add_argument("--rpc", default="https://rpc.testnet.arc.io")
    ap.add_argument("--chain-id", type=int, default=5042002)
    ap.add_argument("--interval", type=int, default=60)
    args = ap.parse_args()

    from acr_core.config import ACRSettings

    ACRSettings.model_config["env_file"] = None
    from acr_core import config as cfg
    from acr_evidence import worker
    from acr_evidence.runtime import build_deps, load_env_file

    spool = Path(args.spool).expanduser()
    worker.dirs(spool)

    if args.status:
        print(json.dumps(worker.status(spool), indent=1, default=str))
        return 0
    if args.retry_dead:
        src = spool / "dead" / args.retry_dead
        if not src.exists():
            sys.exit(f"no dead item {args.retry_dead}")
        for f in ("attempts.jsonl", "reason.json"):
            (src / f).unlink(missing_ok=True)
        shutil.move(str(src), str(spool / "items" / args.retry_dead))
        print(f"requeued {args.retry_dead}")
        return 0

    priv = load_env_file(args.env_file)
    # The make targets run under `env -i`, so a setting that lives only in the
    # private env file must be copied here or it silently reverts to its default.
    for k in ("ACR_EVIDENCE_LEDGER_ADDRESS", "ACR_WALRUS_EPOCHS",
              "ACR_WALRUS_MIN_SUI", "ACR_WALRUS_MIN_WAL", "ACR_WALRUS_AGGREGATOR_URLS"):
        if priv.get(k):
            os.environ.setdefault(k, priv[k])
    os.environ.setdefault("ACR_ARC_RPC_URL", args.rpc)
    os.environ.setdefault("ACR_ARC_CHAIN_ID", str(args.chain_id))
    cfg.reset_settings()
    s = cfg.get_settings()
    if not s.evidence_ledger_address:
        sys.exit("set ACR_EVIDENCE_LEDGER_ADDRESS (env or the private env file)")
    if not priv.get("MORSE_PRIVATE_KEY") or not priv.get("MORSE_PUBLICATION"):
        sys.exit("MORSE_PRIVATE_KEY and MORSE_PUBLICATION must be in the private env file")

    lock = open(spool / ".worker.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("another worker holds the spool lock")

    deps, port = build_deps(s, priv, spool)
    if int(port.w3.eth.chain_id) != args.chain_id:
        sys.exit(f"refusing: RPC chain {port.w3.eth.chain_id} != {args.chain_id}")
    print(f"worker: recorder {port.address} -> ledger {s.evidence_ledger_address}; "
          f"morse {deps.network}/{deps.publication} for {deps.epochs} epochs "
          f"(pause below {deps.min_sui} SUI / {deps.min_wal} WAL); spool {spool}", flush=True)

    while True:
        try:
            res = worker.run_once(deps)
            if res:
                print(json.dumps({"at": int(time.time()), **res}), flush=True)
            if any(v.startswith("halt") for v in res.values()):
                print("HALT: Morse refused authorization; fix the key/cap, then restart.", flush=True)
                return 4
        except Exception as exc:  # noqa: BLE001 — a bad pass must not end the soak
            print(f"pass failed: {exc!r}", flush=True)
            if args.once:
                return 1
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
